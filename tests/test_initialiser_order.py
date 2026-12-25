"""Builds the analyser for initialisers that depend on their order, and runs it on a class for each case."""

import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from pull_request import ROOT

CHECK = ROOT / "actions" / "code-quality"
PROJECT = """<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <TargetFramework>net10.0</TargetFramework>
    <ImplicitUsings>enable</ImplicitUsings>
  </PropertyGroup>
</Project>
"""
# Each line that ends in `// !` takes a value after an earlier line did, and cleanup can change that order.
SOURCE = """
using System.Data.Common;
using JetBrains.Annotations;

class Reader(BinaryReader reader)
{
    int version = reader.ReadInt32();
    int floor = reader.ReadInt32(); // !
    string name = reader.ReadString().Trim(); // !
}

record Dice(Random random)
{
    readonly int first = random.Next(6);
    public int Second { get; } = 1 + random.Next(6); // !
}

class Counter(int start)
{
    static int count;
    int id = count++;
    int other = Interlocked.Increment(ref count); // !
    int low = start++;
    int high = start++; // !
    int made = Ids.NextId();
    int later = Ids.NextId(); // !
}

class Passed(Stream stream)
{
    Header header = Header.Parse(stream);
    byte[] body = stream.ReadAll(); // !
}

class Built(BinaryReader reader)
{
    Header header = new(reader);
    Header next = new(reader); // !
}

class Inside(Run run)
{
    int first = run.Loot.Next();
    int second = run.Loot.Next(); // !
    int other = run.Map.Next();
}

class Properties(BinaryReader reader)
{
    public int Version { get; } = reader.ReadInt32();
    public int Floor { get; } = reader.ReadInt32(); // !

    record struct Nested(BinaryReader reader)
    {
        int version = reader.ReadInt32();
        int floor = reader.ReadInt32(); // !
    }
}

[NoReorder]
class MarkedButReturned(BinaryReader reader)
{
    int version = reader.ReadInt32();
    int floor = reader.ReadInt32(); // !
    int name = reader.ReadInt32(); // !
    public int Floor => floor;
    public int Name { get { return name; } }
}

struct StructButReturned(BinaryReader reader)
{
    int version = reader.ReadInt32();
    int floor = reader.ReadInt32(); // !
    public int Floor => floor;
}

[NoReorder]
class Marked(BinaryReader reader)
{
    int version = reader.ReadInt32();
    int floor = reader.ReadInt32();
    public int Next => floor + 1;
    public int Name { get; } = reader.ReadInt32();
}

struct InStruct(BinaryReader reader)
{
    int version = reader.ReadInt32();
    int floor = reader.ReadInt32();
}

class InConstructor
{
    int version;
    int floor;

    public InConstructor(BinaryReader reader)
    {
        version = reader.ReadInt32();
        floor = reader.ReadInt32();
    }
}

class Ordinary(
    string path, Random random, Random other, Stream stream, IServiceProvider services, List<int> numbers, Run run,
    DbDataReader row, Settings settings)
{
    static readonly Random seeded = new(1);
    static int a = seeded.Next();
    static int b = seeded.Next();
    TimeSpan delay = TimeSpan.FromSeconds(5);
    TimeSpan limit = TimeSpan.FromSeconds(9);
    List<int> list = new();
    List<int> copy = new() { Capacity = 4 };
    string title = nameof(Ordinary);
    string text = File.ReadAllText(path);
    string more = File.ReadAllText(path + "2");
    Lazy<int> once = new(() => random.Next());
    Func<int> again = () => random.Next();
    int one = random.Next();
    int two = other.Next();
    int three = Random.Shared.Next();
    int four = Random.Shared.Next();
    int five = run.Loot.Next();
    int six = run.Map.Next();
    int seven = Run.Chaotic.Next();
    int eight = Run.Chaotic.Next();
    Run deck = new(random);
    Run loot = new(random);
    int id = row.GetInt32(0);
    string label = row.GetString(1);
    int width = settings.ReadInt("width");
    int height = settings.ReadInt("height");
    StreamReader input = new(stream);
    StreamWriter output = new(stream);
    object first = services.GetService(typeof(int));
    object second = services.GetService(typeof(long));
    int sum = numbers.Sum();
    int max = numbers.Max();
    string upper = path.ToUpper();
    string lower = path.ToLower();
    Guid key = Guid.NewGuid();
    Guid spare = Guid.NewGuid();
}

static class Ids
{
    static int last;
    public static int NextId() => ++last;
    public static byte[] ReadAll(this Stream stream) => new byte[stream.Length];
}

class Header(BinaryReader reader)
{
    public static Header Parse(Stream stream) => new(new BinaryReader(stream));
}

class Run(Random random)
{
    public static Random Chaotic { get; } = new();
    public Random Loot => random;
    public Random Map => random;
}

class Settings
{
    public int ReadInt(string key) => key.Length;
}

namespace JetBrains.Annotations
{
    class NoReorderAttribute : Attribute;
}
"""


class InitialiserOrderTests(unittest.TestCase):
    def test_only_initialisers_that_depend_on_their_order_are_found(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory(ignore_cleanup_errors=True)))
        (folder / "app").mkdir()
        (folder / "app" / "App.csproj").write_text(PROJECT, encoding="utf-8")
        (folder / "app" / "App.cs").write_text(SOURCE, encoding="utf-8")
        rules = f"{(folder / 'rules').as_posix()}/"

        def build(project, *options):
            done = subprocess.run(
                ["dotnet", "build", project, "-nodeReuse:false", "-v:quiet", "-p:UseSharedCompilation=false", *options],
                check=False,
                cwd=folder / "app",
                capture_output=True,
                encoding="utf-8",
            )
            self.assertEqual(done.returncode, 0, done.stdout)
            return done.stdout

        build(
            CHECK / "initialiser-order" / "InitialiserOrder.csproj",
            "-o",
            rules,
            f"-p:BaseIntermediateOutputPath={rules}obj/",
        )
        log = build(
            "App.csproj",
            f"-p:CustomAfterMicrosoftCommonTargets={CHECK / 'shared.targets'}",
            f"-p:InitialiserOrder={rules}InitialiserOrder.dll",
        )
        found = {int(line) for line in re.findall(r"App\.cs\((\d+),\d+\): warning HR0001", log)}
        lines = SOURCE.split("\n")
        self.assertEqual([lines[line - 1] for line in sorted(found)], [line for line in lines if line.endswith("// !")])


if __name__ == "__main__":
    unittest.main()
