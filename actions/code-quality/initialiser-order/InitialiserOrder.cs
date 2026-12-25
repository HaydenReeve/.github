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

    // The name of a method that gives another value each time.
    private static readonly Regex takes = new(
        "^(?:Try)?(?:Read|Dequeue|Pop|Increment|Decrement)(?![a-z])|Next(?![a-z])");

    // The name of a type whose methods mostly do the same.
    private static readonly Regex sources = new("(?:Reader|Stream|Random|Rng|NumberGenerator|Enumerator|Queue|Stack)$");

    public override ImmutableArray<DiagnosticDescriptor> SupportedDiagnostics => [rule];

    public override void Initialize(AnalysisContext context)
    {
        context.ConfigureGeneratedCodeAnalysis(GeneratedCodeAnalysisFlags.None);
        context.RegisterSymbolStartAction(Start, SymbolKind.NamedType);
    }

    private static void Start(SymbolStartAnalysisContext context)
    {
        List<(ISymbol Member, ISymbol Source, Location Place)> uses = [];
        HashSet<ISymbol> returned = new(SymbolEqualityComparer.Default);

        context.RegisterOperationAction(found =>
        {
            ISymbol member = found.Operation is IFieldInitializerOperation field
                ? field.InitializedFields[0]
                : ((IPropertyInitializerOperation)found.Operation).InitializedProperties[0];
            IOperation value = ((ISymbolInitializerOperation)found.Operation).Value;
            if (!member.IsStatic)
            {
                uses.AddRange(Now(value).SelectMany(Used).OfType<ISymbol>().Distinct(SymbolEqualityComparer.Default)
                    .Select(source => (member, source!, value.Syntax.GetLocation())));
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
            bool marked = end.Symbol.GetAttributes().Any(found => found.AttributeClass?.ToDisplayString() == Mark);
            foreach (var group in uses.GroupBy(use => use.Source, SymbolEqualityComparer.Default))
            {
                var turns = group.OrderBy(use => use.Place.SourceTree?.FilePath).ThenBy(use => use.Place.SourceSpan)
                    .ToList();
                // The mark keeps the order of the members, and cleanup still turns a field into a property.
                bool moves = turns.Any(use => returned.Contains(use.Member));
                foreach (var use in marked && !moves ? [] : turns.Skip(1))
                {
                    end.ReportDiagnostic(Diagnostic.Create(
                        rule, use.Place, turns[0].Member.Name, use.Member.Name, use.Source.Name,
                        moves ? "" : $", or mark '{end.Symbol.Name}' with [NoReorder]"));
                }
            }
        });
    }

    /// <summary>Gives each part of an initialiser that runs at once. A lambda in one runs later.</summary>
    private static IEnumerable<IOperation> Now(IOperation operation)
    {
        return operation is IAnonymousFunctionOperation
            ? []
            : operation.ChildOperations.SelectMany(Now).Prepend(operation);
    }

    /// <summary>Gives each source that an operation takes a value from.</summary>
    private static IEnumerable<ISymbol?> Used(IOperation operation)
    {
        switch (operation)
        {
            case IIncrementOrDecrementOperation step:
                return [Source(step.Target)];
            case IAssignmentOperation assignment:
                return [Source(assignment.Target)];
            case IInvocationOperation call:
                bool named = takes.IsMatch(call.TargetMethod.Name);
                IOperation? receiver = Receiver(call);
                return call.Arguments
                    .Where(argument => argument.Parameter?.RefKind == RefKind.Ref || IsSource(argument.Value))
                    .Select(argument => Source(argument.Value))
                    .Append(receiver is null
                        ? named && call.Arguments.IsEmpty ? call.TargetMethod : null
                        : named || IsSource(receiver) ? Source(receiver) : null);
            default:
                return [];
        }
    }

    private static IOperation? Receiver(IInvocationOperation call)
    {
        return call.Instance ?? (call.TargetMethod.IsExtensionMethod ? call.Arguments[0].Value : null);
    }

    private static bool IsSource(IOperation value)
    {
        return sources.IsMatch((value is IConversionOperation cast ? cast.Operand : value).Type?.Name ?? "");
    }

    /// <summary>Gives the parameter or the static member that a value comes from.</summary>
    private static ISymbol? Source(IOperation? value)
    {
        return value switch
        {
            IConversionOperation cast => Source(cast.Operand),
            IParameterReferenceOperation parameter => parameter.Parameter,
            // Nothing depends on the order of `Random.Shared`, because it has no seed.
            IMemberReferenceOperation { Member: { IsStatic: true, Name: not "Shared" } member } => member,
            IMemberReferenceOperation member => Source(member.Instance),
            IInvocationOperation call => Source(Receiver(call)),
            _ => null
        };
    }
}
