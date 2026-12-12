using System.Text.Json.Nodes;
using NativeQpdf.Tests.Helpers;
using NUnit.Framework;
using QuestPDF.Qpdf;

namespace NativeQpdf.Tests;

public class FileJobTests
{
    [Test]
    public void PageSelection()
    {
        var output = ExecuteJob("page_selection_job.json");

        var input = PdfValidator.Validate(TestFiles.ReadBytes("input_normal.pdf"));
        var document = PdfValidator.Validate(output);

        Assert.That(document.PageTexts, Is.EqualTo(input.PageTexts.Skip(1).Take(3)), "The document must contain pages 2-4 of the input");
    }

    [Test]
    public void Password()
    {
        var output = ExecuteJob("password_job.json");

        PdfValidator.AssertRequiresPassword(output);
        PdfValidator.Validate(output, "user_password");
        PdfValidator.Validate(output, "owner_password");
    }

    [Test]
    public void AttachmentWithMetadata()
    {
        var output = ExecuteJob("attachment_job.json", ZugferdMetadata.AddTo);
        var document = PdfValidator.Validate(output);

        Assert.That(document.Attachments.GetValueOrDefault("factur-x.xml"), Is.EqualTo(TestFiles.ReadBytes("zugfred.xml")), "The document must contain the invoice attachment");
        Assert.That(document.XmpMetadata, Does.Contain(ZugferdMetadata.Extension));
    }

    // On Windows, qpdf converts UTF-8 paths to UTF-16 before opening files.
    // The input, the attachment and the output are all in a directory with non-ASCII characters,
    // including a character outside the Basic Multilingual Plane, so both reading and writing are covered.
    [Test]
    public void NonAsciiPaths()
    {
        var directory = Path.Combine(TestFiles.OutputPath, "zażółć gęślą jaźń 文档 📄");
        Directory.CreateDirectory(directory);

        var inputFile = Path.Combine(directory, "wejście.pdf");
        var attachmentFile = Path.Combine(directory, "załącznik.xml");
        var outputFile = Path.Combine(directory, "wyjście.pdf");

        File.Copy(Path.Combine(TestFiles.InputPath, "input_normal.pdf"), inputFile, true);
        File.Copy(Path.Combine(TestFiles.InputPath, "zugfred.xml"), attachmentFile, true);

        var job = new JsonObject
        {
            ["inputFile"] = inputFile,
            ["outputFile"] = outputFile,
            ["addAttachment"] = new JsonArray
            {
                new JsonObject
                {
                    ["key"] = "invoice",
                    ["file"] = attachmentFile,
                    ["filename"] = "załącznik.xml"
                }
            }
        };

        var document = PdfValidator.Validate(JobRunner.ExecuteWithFiles(job));
        var input = PdfValidator.Validate(TestFiles.ReadBytes("input_normal.pdf"));

        Assert.That(document.PageTexts, Is.EqualTo(input.PageTexts));
        Assert.That(document.Attachments.GetValueOrDefault("załącznik.xml"), Is.EqualTo(TestFiles.ReadBytes("zugfred.xml")));
    }

    // Another program, for example a spreadsheet editor, may keep an input file open for writing.
    // qpdf must still be able to read the file.
    [Test]
    public void InputFileOpenForWritingElsewhere()
    {
        var inputFile = Path.Combine(TestFiles.OutputPath, "input_open_for_writing.pdf");
        File.Copy(Path.Combine(TestFiles.InputPath, "input_normal.pdf"), inputFile, true);

        using var otherWriter = new FileStream(inputFile, FileMode.Open, FileAccess.ReadWrite, FileShare.ReadWrite);

        var job = new JsonObject
        {
            ["inputFile"] = inputFile,
            ["outputFile"] = Path.Combine(TestFiles.OutputPath, "output_input_open_for_writing.pdf")
        };

        PdfValidator.Validate(JobRunner.ExecuteWithFiles(job));
    }

    [Test]
    public void BrokenInputFile()
    {
        var inputFile = Path.Combine(TestFiles.OutputPath, "input_broken.pdf");
        File.WriteAllText(inputFile, "This is not a PDF document.");

        var job = new JsonObject
        {
            ["inputFile"] = inputFile,
            ["outputFile"] = Path.Combine(TestFiles.OutputPath, "output_broken.pdf")
        };

        var exception = Assert.Throws<Exception>(() => QpdfAPI.ExecuteJob(job.ToJsonString()));
        Assert.That(exception.Message, Does.Contain("input_broken.pdf"));
    }

    [Test]
    public void MissingInputFile()
    {
        var job = new JsonObject
        {
            ["inputFile"] = Path.Combine(TestFiles.OutputPath, "input_missing.pdf"),
            ["outputFile"] = Path.Combine(TestFiles.OutputPath, "output_missing.pdf")
        };

        var exception = Assert.Throws<Exception>(() => QpdfAPI.ExecuteJob(job.ToJsonString()));
        Assert.That(exception.Message, Does.Contain("input_missing.pdf"));
    }

    private static byte[] ExecuteJob(string jobFile, Func<string?, string>? transformMetadata = null)
    {
        return JobRunner.ExecuteWithFiles(TestFiles.ReadJob(jobFile), transformMetadata);
    }
}
