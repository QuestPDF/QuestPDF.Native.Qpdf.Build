using NativeQpdf.Tests.Helpers;
using NUnit.Framework;
using QuestPDF.Qpdf;

namespace NativeQpdf.Tests;

// QuestPDF counts the pages of an input file with the document functions of qpdf (qpdf_init, qpdf_read, ...),
// not with a job. These tests also make sure that the native library exports those functions.
public class PageCountTests
{
    private const string InputFile = "input_normal.pdf";
    private const int InputFilePageCount = 5;

    [Test]
    public void FromFile()
    {
        var pageCount = QpdfAPI.TryGetPageCount(Path.Combine(TestFiles.InputPath, InputFile), null);
        Assert.That(pageCount, Is.EqualTo(InputFilePageCount));
    }

    [Test]
    public void FromMemory()
    {
        var pageCount = QpdfAPI.TryGetPageCount(null, TestFiles.ReadBytes(InputFile));
        Assert.That(pageCount, Is.EqualTo(InputFilePageCount));
    }

    [Test]
    public void EncryptedDocument()
    {
        var job = TestFiles.ReadJob("password_job.json");
        job["outputFile"] = Path.Combine(TestFiles.OutputPath, "output_page_count_password.pdf");
        var encrypted = JobRunner.ExecuteWithFiles(job);

        Assert.That(QpdfAPI.TryGetPageCount(null, encrypted, "user_password"), Is.EqualTo(InputFilePageCount));
        Assert.That(QpdfAPI.TryGetPageCount(null, encrypted, "wrong_password"), Is.Null);
    }

    [Test]
    public void BrokenContent()
    {
        var pageCount = QpdfAPI.TryGetPageCount(null, "This is not a PDF document."u8.ToArray());
        Assert.That(pageCount, Is.Null);
    }

    [Test]
    public void MissingFile()
    {
        var pageCount = QpdfAPI.TryGetPageCount(Path.Combine(TestFiles.OutputPath, "input_missing.pdf"), null);
        Assert.That(pageCount, Is.Null);
    }
}
