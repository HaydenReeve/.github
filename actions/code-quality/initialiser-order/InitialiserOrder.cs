using System.Collections.Immutable;
using System.Text.RegularExpressions;

using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.Diagnostics;
using Microsoft.CodeAnalysis.Operations;

/// <summary>
/// Finds initialisers that take values in order from one source, such as two calls to <c>reader.ReadInt32()</c>.
/// </summary>
/// <remarks>
/// Cleanup sorts fields by name, moves properties below them, and turns a field that a property only returns into that
/// property. Each step moves the initialiser too. The values then go to the wrong members, and the code still compiles.
/// The rule can't tell whether cleanup has already done this, so it judges the initialisers in any order.
/// </remarks>
[DiagnosticAnalyzer(LanguageNames.CSharp)]
public sealed class InitialiserOrder : DiagnosticAnalyzer
{
    private const string Mark = "JetBrains.Annotations.NoReorderAttribute";

    private static readonly DiagnosticDescriptor rule = new(
        "HR0001", "Cleanup can move initialisers that depend on their order",
        "'{0}' and '{1}' take values from '{2}' in order, and cleanup can change that order. Check that each one still "
        + "gets the right value. Then set them in the constructor's body{3}.",
        "Reliability", DiagnosticSeverity.Warning, true);

    // The name of a method that takes the next value.
    private static readonly Regex takes = new("^(?:Read|Dequeue|Pop|Increment|Decrement)(?![a-z])|Next(?![a-z])");

    // The name of a type that gives its values in order. Every method of a random generator takes one.
    private static readonly Regex sources = new("(?:Reader|Stream|Enumerator|Random|Rng|NumberGenerator)$");
    private static readonly Regex generators = new("(?:Random|Rng|NumberGenerator)$");
    private static readonly Regex readers = new("Reader$");

    public override ImmutableArray<DiagnosticDescriptor> SupportedDiagnostics => [rule];

    public override void Initialize(AnalysisContext context)
    {
        context.ConfigureGeneratedCodeAnalysis(GeneratedCodeAnalysisFlags.None);
        context.RegisterSymbolStartAction(Start, SymbolKind.NamedType);
    }

    private static void Start(SymbolStartAnalysisContext context)
    {
        List<(ISymbol Member, string Source, Location Place)> uses = [];
        HashSet<ISymbol> returned = new(SymbolEqualityComparer.Default);

        context.RegisterOperationAction(found =>
        {
            ISymbol member = found.Operation is IFieldInitializerOperation field
                ? field.InitializedFields[0]
                : ((IPropertyInitializerOperation)found.Operation).InitializedProperties[0];
            IOperation value = ((ISymbolInitializerOperation)found.Operation).Value;
            if (!member.IsStatic)
            {
                uses.AddRange(Now(value).SelectMany(Used).OfType<string>().Distinct()
                    .Select(source => (member, source, value.Syntax.GetLocation())));
            }
        }, OperationKind.FieldInitializer, OperationKind.PropertyInitializer);

        context.RegisterOperationAction(found =>
        {
            if (found.ContainingSymbol is IMethodSymbol { MethodKind: MethodKind.PropertyGet }
                && found.Operation is IReturnOperation { ReturnedValue: IFieldReferenceOperation value })
            {
                returned.Add(value.Field);
            }
        }, OperationKind.Return);

        context.RegisterSymbolEndAction(end =>
        {
            // Cleanup never reorders the members of a struct, unless it is a record.
            bool kept = end.Symbol is INamedTypeSymbol { TypeKind: TypeKind.Struct, IsRecord: false }
                || end.Symbol.GetAttributes().Any(found => found.AttributeClass?.ToDisplayString() == Mark);
            foreach (var group in uses.GroupBy(use => use.Source))
            {
                var turns = group.OrderBy(use => use.Place.SourceTree?.FilePath).ThenBy(use => use.Place.SourceSpan)
                    .ToList();
                // Cleanup still turns a field into a property there.
                bool moves = turns.Any(use => returned.Contains(use.Member));
                foreach (var use in turns.Skip(kept && !moves ? turns.Count : 1))
                {
                    end.ReportDiagnostic(Diagnostic.Create(
                        rule, use.Place, turns[0].Member.Name, use.Member.Name, use.Source,
                        moves ? "" : $", or mark '{end.Symbol.Name}' with [NoReorder]"));
                }
            }
        });
    }

    /// <summary>Gives each part of an initialiser that runs at once. A lambda in one runs later.</summary>
    private static IEnumerable<IOperation> Now(IOperation operation)
    {
        return operation is not IAnonymousFunctionOperation
            ? operation.ChildOperations.SelectMany(Now).Prepend(operation)
            : [];
    }

    /// <summary>Gives each source that an operation takes a value from.</summary>
    private static IEnumerable<string?> Used(IOperation operation)
    {
        switch (operation)
        {
            case IIncrementOrDecrementOperation step:
                return [Source(step.Target)];
            case ICompoundAssignmentOperation assignment:
                return [Source(assignment.Target)];
            // An object made from a reader reads its own part first, unless it wraps the reader.
            case IObjectCreationOperation creation when !Is(sources, creation):
                return creation.Arguments.Where(argument => Is(readers, argument.Value))
                    .Select(argument => Source(argument.Value));
            case IInvocationOperation { TargetMethod: var method } call:
                IOperation? receiver = call.Instance ?? (method.IsExtensionMethod ? call.Arguments[0].Value : null);
                var arguments = call.Arguments.Where(argument => argument.Value != receiver).ToList();
                bool named = takes.IsMatch(method.Name);
                if (receiver is null && named && arguments.Count == 0)
                {
                    return [$"{method.ContainingType.Name}.{method.Name}"];
                }

                // An argument can choose the value, as in `settings.ReadInt("width")`, except with a known source.
                bool taken = receiver is not null
                    && (Is(generators, receiver) || (named && (arguments.Count == 0 || Is(sources, receiver))));
                return arguments
                    .Where(argument => argument.Parameter?.RefKind == RefKind.Ref
                        || (Is(sources, argument.Value) && !Is(sources, call)))
                    .Select(argument => Source(argument.Value))
                    .Append(taken ? Source(receiver) : null);
            default:
                return [];
        }
    }

    private static bool Is(Regex names, IOperation value)
    {
        return names.IsMatch((value is IConversionOperation cast ? cast.Operand : value).Type?.Name ?? "");
    }

    /// <summary>
    /// Gives the code of a parameter or a static member, or of a member inside one, such as <c>run.Rng</c>.
    /// </summary>
    private static string? Source(IOperation? value)
    {
        return value switch
        {
            IConversionOperation cast => Source(cast.Operand),
            IParameterReferenceOperation => value.Syntax.ToString(),
            // `Random.Shared` and the game's `Rng.Chaotic` have no seed, so their order doesn't matter.
            IMemberReferenceOperation { Member: { IsStatic: true, Name: not ("Shared" or "Chaotic") } } =>
                value.Syntax.ToString(),
            IMemberReferenceOperation { Instance: { } owner } when Source(owner) is not null => value.Syntax.ToString(),
            _ => null
        };
    }
}
