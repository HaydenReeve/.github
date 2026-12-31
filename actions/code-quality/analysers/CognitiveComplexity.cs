using System.Collections.Immutable;

using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;
using Microsoft.CodeAnalysis.CSharp.Syntax;
using Microsoft.CodeAnalysis.Diagnostics;

namespace Analysers;

/// <summary>
///     Scores each member as Appendix B of the paper "Cognitive Complexity" says, and reports each
///     score over the limit.
/// </summary>
/// <remarks>
///     The paper doesn't name C#'s own features. The choice for each one is in
///     <c>tests/test_cognitive_complexity.py</c>.
/// </remarks>
[DiagnosticAnalyzer(LanguageNames.CSharp)]
public sealed class CognitiveComplexity : DiagnosticAnalyzer
{
    private static readonly DiagnosticDescriptor rule = new(
        "HR0002",
        "A member is hard to follow",
        "'{0}' has a cognitive complexity of {1}, and the limit is {2}. Nest its code less, or move a part of it into a "
        + "method of its own.",
        "Maintainability",
        DiagnosticSeverity.Warning,
        true
    );

    /// <inheritdoc/>
    public override ImmutableArray<DiagnosticDescriptor> SupportedDiagnostics => [rule];

    /// <inheritdoc/>
    public override void Initialize(AnalysisContext context)
    {
        context.ConfigureGeneratedCodeAnalysis(GeneratedCodeAnalysisFlags.None);
        context.RegisterCompilationStartAction(Start);
    }

    private static void Start(CompilationStartAnalysisContext context)
    {
        List<(ISymbol[] Functions, int Score, int Limit)> members = [];
        List<(ISymbol Caller, ISymbol Called)> calls = [];

        context.RegisterCodeBlockAction(found =>
            {
                if (!context
                        .Options.AnalyzerConfigOptionsProvider.GetOptions(found.CodeBlock.SyntaxTree)
                        .TryGetValue("dotnet_code_quality.HR0002.limit", out string? limit))
                    return;

                SyntaxNode code = found.OwningSymbol switch
                {
                    IFieldSymbol field => field.DeclaringSyntaxReferences[0].GetSyntax(),
                    IPropertySymbol => ((PropertyDeclarationSyntax)found.CodeBlock).Initializer!,
                    _ => found.CodeBlock,
                };
                List<SyntaxNode> nodes = code.DescendantNodes(node => node == code || IsRead(node)).ToList();
                IEnumerable<ISymbol> inside = nodes
                    .OfType<LocalFunctionStatementSyntax>()
                    .Select(function => (ISymbol)found.SemanticModel.GetDeclaredSymbol(function)!);
                members.Add(([found.OwningSymbol, .. inside], Score(code, found), int.Parse(limit)));
                calls.AddRange(nodes.OfType<SimpleNameSyntax>().SelectMany(name => Calls(name, found)));
            }
        );
        context.RegisterCompilationEndAction(end =>
            {
                ILookup<ISymbol, ISymbol> called = calls.ToLookup(
                    call => call.Caller,
                    call => call.Called,
                    SymbolEqualityComparer.Default
                );

                foreach ((ISymbol[] functions, int score, int limit) in members.Where(it =>
                             it.Score + it.Functions.Length > it.Limit
                         ))
                {
                    int total = score + functions.Count(function => Repeats(function, called));
                    if (total > limit)
                        end.ReportDiagnostic(Finding(functions[0], total, limit));
                }
            }
        );
    }

    /// <summary>
    ///     Reports an accessor at its property's name, because the word <c>get</c> doesn't tell two apart.
    /// </summary>
    private static Diagnostic Finding(ISymbol member, int score, int limit)
    {
        return Diagnostic.Create(
            rule,
            ((member as IMethodSymbol)?.AssociatedSymbol ?? member).Locations[0],
            member.ToDisplayString(SymbolDisplayFormat.CSharpShortErrorMessageFormat),
            score,
            limit
        );
    }

    /// <summary>
    ///     Gives the call that a name makes, from the local function or the member that it is in.
    /// </summary>
    private static IEnumerable<(ISymbol Caller, ISymbol Called)> Calls(
        SimpleNameSyntax name,
        CodeBlockAnalysisContext found
    )
    {
        if (found.SemanticModel.GetSymbolInfo(name).Symbol is not IMethodSymbol called)
            yield break;

        LocalFunctionStatementSyntax? local = name.FirstAncestorOrSelf<LocalFunctionStatementSyntax>();
        called = (called.ReducedFrom ?? called).OriginalDefinition;
        yield return (local is null ? found.OwningSymbol : found.SemanticModel.GetDeclaredSymbol(local)!,
            called.PartialImplementationPart ?? called);
    }

    /// <summary>
    ///     Tells whether a function can reach itself, through any number of others.
    /// </summary>
    private static bool Repeats(ISymbol function, ILookup<ISymbol, ISymbol> called)
    {
        HashSet<ISymbol> seen = new(SymbolEqualityComparer.Default);
        Stack<ISymbol> next = new(called[function]);

        while (next.TryPop(out ISymbol? found))
        {
            if (seen.Add(found))
            {
                foreach (ISymbol each in called[found])
                    next.Push(each);
            }
        }

        return seen.Contains(function);
    }

    private static int Score(SyntaxNode code, CodeBlockAnalysisContext found)
    {
        int score = 0;
        Stack<(SyntaxNode, int)> next = new([(code, 0)]);

        while (next.TryPop(out (SyntaxNode, int) at))
        {
            (SyntaxNode node, int depth) = at;
            (int own, int inside) = node switch
            {
                IfStatementSyntax
                {
                    Parent: ElseClauseSyntax,
                } or ElseClauseSyntax
                {
                    Statement: not IfStatementSyntax,
                } => (1, 1),
                IfStatementSyntax or ConditionalExpressionSyntax or SwitchStatementSyntax or SwitchExpressionSyntax
                    or ForStatementSyntax or CommonForEachStatementSyntax or WhileStatementSyntax or DoStatementSyntax
                    or CatchClauseSyntax => (1 + depth, 1),
                LocalFunctionStatementSyntax or QueryExpressionSyntax => (0, 1),
                AnonymousFunctionExpressionSyntax when depth > 0 || found.OwningSymbol is IMethodSymbol => (0, 1),
                WhenClauseSyntax or GotoStatementSyntax => (1, 0),
                _ => (Runs(node, found.SemanticModel), 0),
            };

            score += own;
            foreach (SyntaxNode child in node.ChildNodes().Where(IsRead))
                next.Push((child, child is ElseClauseSyntax ? depth : depth + inside));
        }

        return score;
    }

    /// <summary>
    ///     Leaves out the types below a file's own statements.
    /// </summary>
    private static bool IsRead(SyntaxNode node)
    {
        return node is GlobalStatementSyntax or not MemberDeclarationSyntax;
    }

    /// <summary>
    ///     Counts the runs of one operator in a whole condition, such as 3 in
    ///     <c>a || b &amp;&amp; c || d</c>. A pattern that only lists what a case or a catch takes has
    ///     none.
    /// </summary>
    private static int Runs(SyntaxNode node, SemanticModel model)
    {
        SyntaxNode? outer = node.Parent;
        while (Wraps(outer))
            outer = outer!.Parent;

        if (!Joins(node, model)
            || Joins(outer, model)
            || (node is BinaryPatternSyntax
                && outer is CasePatternSwitchLabelSyntax or SwitchExpressionArmSyntax or CatchFilterClauseSyntax))
            return 0;

        SyntaxKind[] joins =
        [
            .. node
                .DescendantTokens(inner => Joins(inner, model) || Wraps(inner))
                .Select(token => token.Kind() switch
                    {
                        SyntaxKind.AmpersandAmpersandToken or SyntaxKind.AmpersandToken => SyntaxKind.AndKeyword,
                        SyntaxKind.BarBarToken or SyntaxKind.BarToken => SyntaxKind.OrKeyword,
                        _ => token.Kind(),
                    }
                )
                .Where(kind => kind is SyntaxKind.AndKeyword or SyntaxKind.OrKeyword or SyntaxKind.CaretToken),
        ];
        return joins.Where((join, index) => index == 0 || join != joins[index - 1]).Count();
    }

    private static bool Wraps(SyntaxNode? node)
    {
        return node is ParenthesizedExpressionSyntax or ParenthesizedPatternSyntax or IsPatternExpressionSyntax;
    }

    /// <summary>
    ///     Tells whether an operator joins two conditions. A bitwise operator, such as <c>&amp;</c>, does
    ///     so only between two bools.
    /// </summary>
    private static bool Joins(SyntaxNode? node, SemanticModel model)
    {
        return node?.Kind() switch
        {
            SyntaxKind.LogicalAndExpression or SyntaxKind.LogicalOrExpression => true,
            SyntaxKind.AndPattern or SyntaxKind.OrPattern => true,
            SyntaxKind.BitwiseAndExpression or SyntaxKind.BitwiseOrExpression or SyntaxKind.ExclusiveOrExpression =>
                model.GetTypeInfo(node).Type?.SpecialType == SpecialType.System_Boolean,
            _ => false,
        };
    }
}
