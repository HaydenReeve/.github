"""Scores each example that the paper prints, and one member for each choice about a C# feature.

The paper is "Cognitive Complexity" by G. Ann Campbell, version 1.7. https://www.sonarsource.com/docs/CognitiveComplexity.pdf
"""

import re
import unittest

from analysers import CHECK, warnings

# Each line that ends in `// = 7` declares a member with that score. A member without one scores 0.
SETTINGS = "dotnet_code_quality.HR0002.limit = 0"
FOUND = re.compile(r"App\.cs\((\d+),\d+\): warning HR0002: '.+?' has a cognitive complexity of (\d+)")

# The paper's examples in C#, in its order, each with the score that it prints. A label's `continue` becomes a `goto`,
# and JavaScript's `options || (options = {})` becomes a call. It has one more example, which wraps a method in `#if`.
# Its main text counts `#if`, but its specification leaves it out, and so does the rule.
PAPER = """
using System.Text;

class Introduction
{
    int SumOfPrimes(int max) // = 7
    {
        int total = 0;
        for (int i = 1; i <= max; ++i)
        {
            for (int j = 2; j < i; ++j)
            {
                if (i % j == 0)
                {
                    goto Next;
                }
            }
            total += i;
            Next: ;
        }
        return total;
    }

    string GetWords(int number) // = 1
    {
        switch (number)
        {
            case 1: return "one";
            case 2: return "a couple";
            case 3: return "a few";
            default: return "lots";
        }
    }
}

class Rules(bool a, bool b, bool c, bool d, bool e, bool f)
{
    object Shorthand(Rules item) => item?.ToString() ?? "";
    bool OneRun() => a && b && c && d; // = 1

    void MixedRuns() // = 4
    {
        if (a && b && c || d || e && f) { }
    }

    void NegatedRun() // = 3
    {
        if (a && !(b && c)) { }
    }

    void MyMethod() // = 9
    {
        try
        {
            if (a)
            {
                for (int i = 0; i < 10; i++)
                {
                    while (b) { }
                }
            }
        }
        catch (Exception error) when (error is ArgumentException or FormatException)
        {
            if (b) { }
        }
    }

    void MyMethod2() // = 2
    {
        Action r = () =>
        {
            if (a) { }
        };
    }
}

class Appendix(Symbols symbols, Entry first, TransactionIndex index, Model self)
{
    const int TimedOut = 1, Aborted = 2, Longest = 3;

    Symbol OverriddenSymbolFrom(Symbol type) // = 19
    {
        if (type.IsUnknown)
        {
            return symbols.Unknown;
        }
        bool unknownFound = false;
        foreach (Symbol overrideSymbol in type.Lookup("name"))
        {
            if (overrideSymbol.IsMethod && !overrideSymbol.IsStatic)
            {
                if (CanOverride(overrideSymbol))
                {
                    bool? overriding = CheckOverridingParameters(overrideSymbol, type);
                    if (overriding == null)
                    {
                        if (!unknownFound)
                        {
                            unknownFound = true;
                        }
                    }
                    else if (overriding.Value)
                    {
                        return overrideSymbol;
                    }
                }
            }
        }
        if (unknownFound)
        {
            return symbols.Unknown;
        }
        return null;
    }

    void AddVersion(Entry entry, Transaction txn) // = 35
    {
        while (true)
        {
            try
            {
                lock (this)
                {
                    if (first != null)
                    {
                        if (first.Version > entry.Version)
                        {
                            throw new RollbackException();
                        }
                        if (txn.IsActive)
                        {
                            for (Entry e = first; e != null; e = e.Previous)
                            {
                                long version = e.Version;
                                long depends = index.WwDependency(version, txn, 0);
                                if (depends == TimedOut)
                                {
                                    throw new WwRetryException(version);
                                }
                                if (depends != 0 && depends != Aborted)
                                {
                                    throw new RollbackException();
                                }
                            }
                        }
                    }
                    entry.Previous = first;
                    first = entry;
                    break;
                }
            }
            catch (WwRetryException re)
            {
                try
                {
                    long depends = index.WwDependency(re.Version, txn, Longest);
                    if (depends != 0 && depends != Aborted)
                    {
                        throw new RollbackException();
                    }
                }
                catch (ThreadInterruptedException ie)
                {
                    throw new PersistitInterruptedException(ie);
                }
            }
            catch (ThreadInterruptedException ie)
            {
                throw new PersistitInterruptedException(ie);
            }
        }
    }

    static string ToRegexp(string antPattern, string directorySeparator) // = 20
    {
        string escaped = '\\\\' + directorySeparator;
        StringBuilder sb = new(antPattern.Length);
        sb.Append('^');
        int i = antPattern.StartsWith("/") || antPattern.StartsWith("\\\\") ? 1 : 0;
        while (i < antPattern.Length)
        {
            char ch = antPattern[i];
            if (Special.IndexOf(ch) != -1)
            {
                sb.Append('\\\\').Append(ch);
            }
            else if (ch == '*')
            {
                if (i + 1 < antPattern.Length && antPattern[i + 1] == '*')
                {
                    if (i + 2 < antPattern.Length && IsSlash(antPattern[i + 2]))
                    {
                        sb.Append("(?:.*").Append(escaped).Append("|)");
                        i += 2;
                    }
                    else
                    {
                        sb.Append(".*");
                        i += 1;
                    }
                }
                else
                {
                    sb.Append("[^").Append(escaped).Append("]*?");
                }
            }
            else if (ch == '?')
            {
                sb.Append("[^").Append(escaped).Append(']');
            }
            else if (IsSlash(ch))
            {
                sb.Append(escaped);
            }
            else
            {
                sb.Append(ch);
            }
            i++;
        }
        sb.Append('$');
        return sb.ToString();
    }

    Model Save(object options, Func<object, bool> callback) // = 20
    {
        if (options is Delegate)
        {
            callback = (Func<object, bool>)options;
            options = new();
        }
        _ = options != null || Reset(out options);
        self.Validate(self.ToJson(), error =>
        {
            if (error != null)
            {
                _ = callback != null && callback(error);
                return;
            }
            self.Sync(self.IsNew ? "create" : "update", options, (problem, response) =>
            {
                Facade facade = new(options, response);
                if (problem != null)
                {
                    facade.Error = problem;
                    self.Fire("error", facade);
                }
                else
                {
                    if (!self.HasSaveEvent)
                    {
                        self.Publish("save");
                    }
                    if (response != null)
                    {
                        self.SetAttributes(self.Parse(response), options);
                    }
                    self.Fire("save", facade);
                }
                _ = callback != null && callback(problem);
            });
        });
        return self;
    }

    const string Special = "()[]^$.{}+|";
    static bool IsSlash(char ch) => ch is '/';
    static bool Reset(out object options) => (options = new()) != null;
    bool CanOverride(Symbol symbol) => symbol.IsMethod;
    bool? CheckOverridingParameters(Symbol symbol, Symbol type) => symbol == type;
}

record Symbols(Symbol Unknown);
record Symbol(bool IsUnknown, bool IsMethod, bool IsStatic)
{
    public List<Symbol> Lookup(string name) => [];
}
class Entry { public long Version; public Entry Previous; }
record Transaction(bool IsActive);
class TransactionIndex { public long WwDependency(long version, Transaction txn, int wait) => version; }
class RollbackException : Exception;
class WwRetryException(long version) : Exception { public long Version => version; }
class PersistitInterruptedException(Exception inner) : Exception("", inner);
record Facade(object Options, object Response) { public object Error; }
class Model
{
    public bool IsNew, HasSaveEvent;
    public object ToJson() => null;
    public object Parse(object response) => response;
    public void Validate(object json, Action<object> then) => then(json);
    public void Sync(string how, object options, Action<object, object> then) => then(how, options);
    public void Fire(string name, Facade facade) { }
    public void Publish(string name) { }
    public void SetAttributes(object parsed, object options) { }
}
"""

# One member for each C# feature that the paper doesn't name, below the choice for it.
CHOICES = """
// A file's own statements are one method, and the types below them have scores of their own.
if (args.Length > 1) { } // = 1

class Switches(int number, bool a, bool b, object item)
{
    // A `switch` expression is a `switch`, so it adds one for all its arms. `or` and `and` in an arm only list its cases,
    // but a condition inside a part of the pattern counts.
    string Arms() => number switch // = 1
    {
        1 or 2 => "few",
        > 2 and < 9 => "some",
        _ => "many"
    };

    bool Parts() => item switch // = 2
    {
        string { Length: > 3 and < 9 } => true,
        _ => false
    };

    // A `switch` is cheap because it compares one value with a list. `when` compares anything, so it costs what an
    // `else if` costs.
    string Guards() => number switch // = 3
    {
        _ when a => "a",
        _ when b => "b",
        _ => ""
    };

    void Sections() // = 4
    {
        switch (item)
        {
            case int or long:
            case string text when text.Length > 3 && a:
                break;
            case null:
                goto case "";
            case "":
                break;
        }
    }

    // Each `switch` or `? :` inside another one is nested.
    string Nested() => a ? "a" : b ? "b" : number switch { 1 => "c", _ => "d" }; // = 6
}

class Conditions(int number, bool a, bool b, bool c, bool d, List<int> list)
{
    // `and` and `or` after `is` say what `&&` and `||` say, so they count, and join the same runs.
    bool Range() => number is > 1 and < 5; // = 1
    bool Outside() => number is < 1 or > 5 and < 9 or 20; // = 3
    bool Not() => number is not (1 or 2); // = 1
    bool Ranges() => number is > 1 and < 5 && number is not 3 && a; // = 1
    bool Inside() => list is { Count: 1 or 2 } && a; // = 2

    // The operators run from left to right, and brackets don't end a run.
    bool Alternating() => a || b && c || d; // = 3
    bool Brackets() => a && (b && c) && d; // = 1
    bool Apart() => (a && b) || (c && d); // = 3

    // Between two bools, a single `&` or `|` joins conditions too. Between numbers it doesn't.
    bool Single() => a & b | c && d; // = 3
    int Mask() => number & 1 | 8;

    // A shorter way to handle null is free, as the paper says of its own example.
    int Free(List<int> other) => (other ?? list)?.Count ?? 0;

    // These don't branch, or they leave early.
    int Plain()
    {
        using MemoryStream stream = new();
        lock (list) { checked { number++; } }
        try { return number; } finally { list.Clear(); }
    }

    // A filter on a catch isn't a branch of its own, and its operators count. A list of types is free, because the
    // paper adds one for a catch however many types it has.
    void Filters() // = 3
    {
        try { }
        catch (IOException) when (a && b) { }
        catch (Exception error) when (error is FormatException or ArgumentException) { }
    }

    // A condition is inside its `if`, so what it contains is nested.
    void InCondition() // = 5
    {
        if (a ? b : c) { }
        else if (b) { }
        else { }
    }
}

class Functions(List<int> numbers, bool a)
{
    // A lambda or a local function adds to the method around it, one level deeper, and adds nothing itself.
    int Local() // = 8
    {
        return Count(1);

        int Count(int start)
        {
            if (a)
            {
                foreach (int number in numbers) { start += number; }
            }
            return a && start > 1 ? start : 0;
        }
    }

    // A query is a chain of lambdas in other words, so it scores the same as one.
    object Query() => from number in numbers where number > 1 && a select a ? number : 0; // = 3
    object Chain() => numbers.Where(number => number > 1 && a).Select(number => a ? number : 0); // = 3

    // A lambda in a field has no method around it, so it doesn't nest. Fields that share a type have their own scores.
    Func<int, int> field = number => number > 1 ? 1 : 0; // = 1
    int first = Math.Max(1, 2),
        second = Environment.ProcessId > 1 ? 1 : 0; // = 1

    // Each accessor, constructor, and operator is a member of its own. An accessor's score is at the property's name.
    int Property { get => a ? 1 : 0; set { } } // = 1
    int Short => a ? 1 : 0; // = 1
    int Kept { get => a ? 1 : field; set => field = a ? 1 : 0; } = numbers == null ? 1 : 0; // = 1
    int Default { get; } = numbers == null ? 1 : 0; // = 1
    Functions(int number) : this([], false) { if (number > 1) { } } // = 1
    public static int operator +(Functions left, int right) => right > 1 ? 1 : 0; // = 1
}

static class Extended
{
    internal static int Next(this Recursion each) => each.Next(); // = 1
}

partial class Recursion
{
    List<Recursion> inside = [];

    partial void InParts();
    partial void InParts() => InParts(); // = 1

    // Each function that can reach itself adds one, through a call or as a method group.
    int Direct(int depth) => Direct(depth - 1); // = 1
    int There() => Back(); // = 1
    int Back() => There(); // = 1
    int Caller() => There();
    IEnumerable<Recursion> Group() => inside.SelectMany(each => each.Group()); // = 1
    static IEnumerable<Recursion> Passed(Recursion each) => each.inside.SelectMany(Passed); // = 1
    int Local() // = 1
    {
        return Again(1);
        int Again(int depth) => Again(depth - 1);
    }
    string Name() => nameof(Name);
    public override string ToString() => base.ToString();
}
"""

# One member on each limit, and one over it.
LIMITS = """
class Limits(int n, bool a)
{
    void Fifteen() { if (a) { if (a) { if (a) { if (a) { if (a) { } } } } } }
    void Sixteen() { if (a) { if (a) { if (a) { if (a) { if (a) { } } } } } if (a) { } } // HR0002
    void TwentyFive() { switch (n) { CASES default: break; } }
    void TwentySix() { switch (n) { CASES case 23: break; default: break; } } // CA1502
}
""".replace("CASES", " ".join(f"case {case}: break;" for case in range(23)))


class CognitiveComplexityTests(unittest.TestCase):
    maxDiff = None

    def check(self, source, *options):
        log = warnings(self, source, SETTINGS, *options)
        found = {source.split("\n")[int(line) - 1].strip(): int(score) for line, score in FOUND.findall(log)}
        named = {
            line.strip(): int(line.rpartition("// = ")[2])
            for line in source.split("\n")
            if re.search(r"// = \d+$", line)
        }
        self.assertEqual(found, named)

    def test_the_papers_own_examples_have_the_scores_it_prints(self):
        self.check(PAPER)

    def test_each_csharp_feature_has_the_score_that_was_chosen_for_it(self):
        self.check(CHOICES, "-p:OutputType=Exe")

    def test_a_member_over_either_shared_limit_is_found(self):
        log = warnings(self, LIMITS, (CHECK / "rules" / ".editorconfig").read_text(encoding="utf-8"))
        found = set(re.findall(r"App\.cs\((\d+),\d+\): warning (HR0002|CA1502)", log))
        lines = enumerate(LIMITS.split("\n"), 1)
        self.assertEqual(found, {(str(at), line.rpartition("// ")[2]) for at, line in lines if "// " in line})


if __name__ == "__main__":
    unittest.main()
