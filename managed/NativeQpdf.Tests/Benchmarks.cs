using System.Diagnostics;
using System.Text.Json.Nodes;
using NativeQpdf.Tests.Helpers;
using NUnit.Framework;
using QuestPDF.Qpdf;

// Outside the NativeQpdf.Tests namespace, so the version check of the test fixture does not apply:
// the benchmark also runs against older builds of the native library.
namespace NativeQpdf.Benchmarks;

public class Benchmarks
{
    private const int WarmupIterations = 5;
    private const int MeasuredIterations = 60;

    [Test]
    public void MeasureJobs()
    {
        if (Environment.GetEnvironmentVariable("QPDF_BENCHMARK") != "1")
            Assert.Ignore("Set QPDF_BENCHMARK=1 to run the benchmark");

        var label = Environment.GetEnvironmentVariable("QPDF_BENCHMARK_LABEL") ?? "native";
        var normal = TestFiles.ReadBytes("input_normal.pdf");
        var pdfa = TestFiles.ReadBytes("input_pdfa_3b.pdf");
        var xml = TestFiles.ReadBytes("zugfred.xml");

        Measure(label, "page_selection", () => Run(
            new JsonObject { ["inputFile"] = Ref("in"), ["outputFile"] = QpdfAPI.OutputBufferReference, ["pages"] = new JsonArray { new JsonObject { ["file"] = ".", ["range"] = "2-4" } } },
            new() { ["in"] = normal }));

        Measure(label, "password", () => Run(
            new JsonObject { ["inputFile"] = Ref("in"), ["outputFile"] = QpdfAPI.OutputBufferReference, ["allowWeakCrypto"] = "", ["encrypt"] = new JsonObject { ["userPassword"] = "u", ["ownerPassword"] = "o", ["128bit"] = new JsonObject { ["print"] = "low" } } },
            new() { ["in"] = normal }));

        var copies = new JsonArray();
        for (var i = 0; i < 20; i++)
            copies.Add(new JsonObject { ["file"] = ".", ["range"] = "1-z" });

        Measure(label, "merge_20x_recompress", () => Run(
            new JsonObject { ["inputFile"] = Ref("in"), ["outputFile"] = QpdfAPI.OutputBufferReference, ["pages"] = copies.DeepClone(), ["recompressFlate"] = "", ["compressionLevel"] = "9", ["objectStreams"] = "generate" },
            new() { ["in"] = normal }));

        Measure(label, "attachment_metadata", () => Run(
            new JsonObject { ["inputFile"] = Ref("in"), ["outputFile"] = QpdfAPI.OutputBufferReference, ["deterministicId"] = "", ["addAttachment"] = new JsonArray { new JsonObject { ["key"] = "x", ["file"] = Ref("xml"), ["filename"] = "factur-x.xml" } } },
            new() { ["in"] = pdfa, ["xml"] = xml },
            ZugferdMetadata.AddTo));

        Measure(label, "full_rewrite_qdf", () => Run(
            new JsonObject { ["inputFile"] = Ref("in"), ["outputFile"] = QpdfAPI.OutputBufferReference, ["qdf"] = "", ["objectStreams"] = "disable", ["recompressFlate"] = "", ["compressionLevel"] = "9" },
            new() { ["in"] = normal }));
    }

    private static string Ref(string name) => QpdfAPI.BufferReferencePrefix + name;

    private static void Run(JsonObject job, Dictionary<string, byte[]> buffers, Func<string?, string>? transform = null)
    {
        using var output = new MemoryStream();
        QpdfAPI.ExecuteJob(job.ToJsonString(), transform, buffers, output);
    }

    private static void Measure(string label, string name, Action action)
    {
        for (var i = 0; i < WarmupIterations; i++)
            action();

        var samples = new double[MeasuredIterations];
        for (var i = 0; i < MeasuredIterations; i++)
        {
            var stopwatch = Stopwatch.StartNew();
            action();
            samples[i] = stopwatch.Elapsed.TotalMilliseconds;
        }

        Array.Sort(samples);
        var median = samples[MeasuredIterations / 2];
        var p10 = samples[MeasuredIterations / 10];
        var p90 = samples[MeasuredIterations * 9 / 10];
        TestContext.Progress.WriteLine($"[benchmark] {label} {name}: median={median:F2} ms p10={p10:F2} ms p90={p90:F2} ms");
    }
}
