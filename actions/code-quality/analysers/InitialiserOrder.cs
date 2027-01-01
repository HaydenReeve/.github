using System.Collections.Immutable;
using System.Text.RegularExpressions;

using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.Diagnostics;
using Microsoft.CodeAnalysis.Operations;

namespace Analysers;

/// <summary>
///     Finds initialisers that take values in order from one source, such as two calls to
///     <c>reader.ReadInt32()</c>.
/// </summary>
/// <remarks>
///     Cleanup sorts fields by name, moves properties below them, and turns a field that a property
///     only returns into that property. Each step moves the initialiser too. The values then go to the
///     wrong members, and the code still compiles. The rule can't tell whether cleanup has already
///     done this, so it judges the initialisers in any order.
/// </remarks>
[DiagnosticAnalyzer(LanguageNames.CSharp)]
public sealed class InitialiserOrder : DiagnosticAnalyzer
{
    private const string MARK = "JetBrains.Annotations.NoReorderAttribute";

    private static readonly DiagnosticDescriptor rule = new(
        "HR0001",
        "Cleanup can move initialisers that depend on their order",
        "'{0}' and '{1}' take values from '{2}' in order, and cleanup can change that order. Check that each one still "
        + "gets the right value. Then set them in the constructor's body{3}.",
        "Reliability",
        DiagnosticSeverity.Warning,
        true
    );

    /// <summary>
    ///     The name of a method that takes the next value.
    /// </summary>
    private static readonly Regex takes = new("^(?:Read|Dequeue|Pop|Increment|Decrement)(?![a-z])|Next(?![a-z])");

    /// <summary>
    ///     The name of a type that gives its values in order.
    /// </summary>
    private static readonly Regex sources = new("(?:Reader|Stream|Enumerator|Random|Rng|NumberGenerator)$");

    /// <summary>
    ///     The name of a type whose every method takes a value.
    /// </summary>
    private static readonly Regex generators = new("(?:Random|Rng|NumberGenerator)$");

    private static readonly Regex readers = new("Reader$");

    /// <inheritdoc/>
    public override ImmutableArray<DiagnosticDescriptor> SupportedDiagnostics => [rule];

    /// <inheritdoc/>
    public override void Initialize(AnalysisContext context)
    {
        context.ConfigureGeneratedCodeAnalysis(GeneratedCodeAnalysisFlags.None);
        context.RegisterSymbolStartAction(Start, SymbolKind.NamedType);
    }

    private static void Start(SymbolStartAnalysisContext context)
    {
        List<Use> uses = [];
        HashSet<ISymbol> returned = new(SymbolEqualityComparer.Default);

        context.RegisterOperationAction(
            found => uses.AddRange(Uses(found.Operation)),
            OperationKind.FieldInitializer,
            OperationKind.PropertyInitializer
        );
        context.RegisterOperationAction(
            found =>
            {
                if (found is
                    {
                        ContainingSymbol: IMethodSymbol
                        {
                            MethodKind: MethodKind.PropertyGet,
                        },
                        Operation: IReturnOperation
                        {
                            ReturnedValue: IFieldReferenceOperation value,
                        },
                    })
                    _ = returned.Add(value.Field);
            },
            OperationKind.Return
        );
        context.RegisterSymbolEndAction(end =>
            {
                foreach (Diagnostic fault in uses
                             .GroupBy(use => use.Source)
                             .SelectMany(turns => Faults(end.Symbol, turns, returned)))
                    end.ReportDiagnostic(fault);
            }
        );
    }

    /// <summary>
    ///     Gives each value that one initialiser takes from a source.
    /// </summary>
    private static IEnumerable<Use> Uses(IOperation initialiser)
    {
        ISymbol member = initialiser is IFieldInitializerOperation field
            ? field.InitializedFields[0]
            : ((IPropertyInitializerOperation)initialiser).InitializedProperties[0];
        IOperation value = ((ISymbolInitializerOperation)initialiser).Value;
        return member.IsStatic
            ? []
            : Now(value)
                .SelectMany(Used)
                .OfType<string>()
                .Distinct()
                .Select(source => new Use(member, source, value.Syntax.GetLocation()));
    }

    /// <summary>
    ///     Reports each initialiser after the first that takes a value from one source.
    /// </summary>
    /// <remarks>
    ///     Cleanup never reorders the members of a struct, unless it is a record. It still turns a field
    ///     there into the property that returns it.
    /// </remarks>
    private static IEnumerable<Diagnostic> Faults(ISymbol type, IEnumerable<Use> uses, HashSet<ISymbol> returned)
    {
        List<Use> turns = uses
            .OrderBy(use => use.Place.SourceTree?.FilePath, StringComparer.Ordinal)
            .ThenBy(use => use.Place.SourceSpan)
            .ToList();
        bool moves = turns.Any(use => returned.Contains(use.Member));
        bool kept = type is INamedTypeSymbol
            {
                TypeKind: TypeKind.Struct, IsRecord: false,
            }
            || type.GetAttributes().Any(found => found.AttributeClass?.ToDisplayString() == MARK);
        return turns
            .Skip(kept && !moves ? turns.Count : 1)
            .Select(use => Diagnostic.Create(
                    rule,
                    use.Place,
                    turns[0].Member.Name,
                    use.Member.Name,
                    use.Source,
                    moves ? "" : $", or mark '{type.Name}' with [NoReorder]"
                )
            );
    }

    /// <summary>
    ///     Gives each part of an initialiser that runs at once. A lambda in one runs later.
    /// </summary>
    private static IEnumerable<IOperation> Now(IOperation operation)
    {
        return operation is not IAnonymousFunctionOperation
            ? operation.ChildOperations.SelectMany(Now).Prepend(operation)
            : [];
    }

    /// <summary>
    ///     Gives each source that an operation takes a value from.
    /// </summary>
    /// <remarks>
    ///     An object made from a reader reads its own part first, unless it wraps the reader. An argument
    ///     of a call can choose the value, as in <c>settings.ReadInt("width")</c>, except with a known
    ///     source.
    /// </remarks>
    private static IEnumerable<string?> Used(IOperation operation)
    {
        switch (operation)
        {
            case IIncrementOrDecrementOperation step:
                return [SourceOf(step.Target)];

            case ICompoundAssignmentOperation assignment:
                return [SourceOf(assignment.Target)];

            case IObjectCreationOperation creation when !Is(sources, creation):
                return creation
                    .Arguments.Where(argument => Is(readers, argument.Value))
                    .Select(argument => SourceOf(argument.Value));

            case IInvocationOperation
            {
                TargetMethod: var method,
            } call:
                IOperation? receiver = call.Instance ?? (method.IsExtensionMethod ? call.Arguments[0].Value : null);
                List<IArgumentOperation> arguments
                    = call.Arguments.Where(argument => argument.Value != receiver).ToList();
                bool named = takes.IsMatch(method.Name);
                if (receiver is null && named && arguments.Count == 0)
                    return [$"{method.ContainingType.Name}.{method.Name}"];

                bool taken = receiver is not null
                    && (Is(generators, receiver) || (named && (arguments.Count == 0 || Is(sources, receiver))));
                return arguments
                    .Where(argument => argument.Parameter?.RefKind == RefKind.Ref
                        || (Is(sources, argument.Value) && !Is(sources, call))
                    )
                    .Select(argument => SourceOf(argument.Value))
                    .Append(taken ? SourceOf(receiver) : null);

            default:
                return [];
        }
    }

    private static bool Is(Regex names, IOperation value)
    {
        return names.IsMatch((value is IConversionOperation cast ? cast.Operand : value).Type?.Name ?? "");
    }

    /// <summary>
    ///     Gives the code of a parameter or a static member, or of a member inside one, such as
    ///     <c>run.Rng</c>.
    /// </summary>
    /// <remarks>
    ///     <c>Random.Shared</c> and the game's <c>Rng.Chaotic</c> have no seed, so their order doesn't
    ///     matter.
    /// </remarks>
    private static string? SourceOf(IOperation? value)
    {
        return value switch
        {
            IConversionOperation cast => SourceOf(cast.Operand),
            IParameterReferenceOperation => value.Syntax.ToString(),
            IMemberReferenceOperation
            {
                Member:
                {
                    IsStatic: true, Name: not ("Shared" or "Chaotic"),
                },
            } => value.Syntax.ToString(),
            IMemberReferenceOperation
            {
                Instance:
                { } owner,
            } when SourceOf(owner) is not null => value.Syntax.ToString(),
            _ => null,
        };
    }

    /// <summary>
    ///     One member whose initialiser takes a value from a source.
    /// </summary>
    private sealed record Use(ISymbol Member, string Source, Location Place);
}
