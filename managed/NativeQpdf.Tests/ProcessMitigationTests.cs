using System.Runtime.InteropServices;
using NUnit.Framework;

namespace NativeQpdf.Tests;

// Reports whether Windows enforces Control Flow Guard and hardware-enforced shadow stacks (CET)
// in the test process. The other tests exercise the native library under these mitigations only
// when they are on, so the CI log has to show it.
//
// When QPDF_EXPECT_SHADOW_STACK=1 and the machine supports CET, the test fails unless shadow stacks
// are on. CI sets it after turning shadow stacks on for the test host, so that the error-path tests
// (C++ exceptions inside the native library) run under shadow stacks.
public class ProcessMitigationTests
{
    private const int ProcessControlFlowGuardPolicy = 7;
    private const int ProcessUserShadowStackPolicy = 15;

    [Test]
    public void ReportProcessMitigations()
    {
        if (!OperatingSystem.IsWindows())
            Assert.Ignore("Process mitigation policies exist only on Windows");

        var process = GetCurrentProcess();
        var cfg = GetPolicyFlags(process, ProcessControlFlowGuardPolicy);
        var shadowStack = GetPolicyFlags(process, ProcessUserShadowStackPolicy);

        TestContext.Progress.WriteLine(
            $"[mitigations] process: {Environment.ProcessPath} ({RuntimeInformation.ProcessArchitecture})");
        TestContext.Progress.WriteLine(
            $"[mitigations] Control Flow Guard: enabled={(cfg & 1) != 0}, strict={(cfg & 4) != 0} (flags {cfg:x})");
        TestContext.Progress.WriteLine(
            $"[mitigations] CET user shadow stack: available={IsCetAvailable()}, enabled={(shadowStack & 1) != 0}, " +
            $"strict={(shadowStack & 0x10) != 0}, block-non-CET-binaries={(shadowStack & 0x20) != 0} (flags {shadowStack:x})");

        if (Environment.GetEnvironmentVariable("QPDF_EXPECT_SHADOW_STACK") == "1" && IsCetAvailable() == bool.TrueString)
            Assert.That(shadowStack & 1, Is.EqualTo(1), "CET shadow stacks are available but not enabled in the test process");
    }

    private static uint GetPolicyFlags(IntPtr process, int policy)
    {
        return GetProcessMitigationPolicy(process, policy, out var flags, (UIntPtr)sizeof(uint)) ? flags : 0;
    }

    private static string IsCetAvailable()
    {
        try
        {
            return IsUserCetAvailableInEnvironment(0).ToString(); // 0 = USER_CET_ENVIRONMENT_WIN32_PROCESS
        }
        catch (EntryPointNotFoundException)
        {
            return "unknown (old Windows)";
        }
    }

    [DllImport("kernel32.dll")]
    private static extern IntPtr GetCurrentProcess();

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool GetProcessMitigationPolicy(IntPtr process, int policy, out uint flags, UIntPtr length);

    [DllImport("kernel32.dll")]
    private static extern bool IsUserCetAvailableInEnvironment(uint environment);
}
