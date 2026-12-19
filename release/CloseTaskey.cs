// Run from the installer's temporary directory, before Restart Manager
// inspects the installation. No dependency on the installed Python runtime.
using System;
using System.Diagnostics;
using System.IO;
using System.Management;
using System.Runtime.InteropServices;
using System.Text;

internal static class CloseTaskey
{
    private delegate bool Visitor(IntPtr window, IntPtr data);

    [DllImport("user32.dll")]
    private static extern bool EnumWindows(Visitor visitor, IntPtr data);
    [DllImport("user32.dll")]
    private static extern uint GetWindowThreadProcessId(IntPtr window, out int process);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern int GetWindowText(IntPtr window, StringBuilder text, int length);
    [DllImport("user32.dll")]
    private static extern bool PostMessage(IntPtr window, uint message, IntPtr wparam, IntPtr lparam);
    [DllImport("shell32.dll", CharSet = CharSet.Unicode)]
    private static extern IntPtr CommandLineToArgvW(string command, out int count);
    [DllImport("kernel32.dll")]
    private static extern IntPtr LocalFree(IntPtr block);

    private static bool UsesTaskeyProfile(int pid)
    {
        string profile = "--user-data-dir=" + Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "Taskey", "app-profile");
        using (var query = new ManagementObjectSearcher(
            "SELECT CommandLine FROM Win32_Process WHERE Name='msedge.exe' AND ProcessId=" + pid))
        using (var rows = query.Get())
        {
            foreach (ManagementObject row in rows)
            {
                string command = row["CommandLine"] as string;
                if (String.IsNullOrEmpty(command)) return false;
                int count;
                IntPtr args = CommandLineToArgvW(command, out count);
                if (args == IntPtr.Zero) return false;
                try
                {
                    for (int i = 1; i < count; ++i)
                    {
                        string arg = Marshal.PtrToStringUni(Marshal.ReadIntPtr(args, i * IntPtr.Size));
                        if (String.Equals(arg, profile, StringComparison.OrdinalIgnoreCase)) return true;
                    }
                }
                finally { LocalFree(args); }
            }
        }
        return false;
    }

    private static bool RequestClose()
    {
        bool failed = false;
        bool found = false;
        bool complete = EnumWindows(delegate(IntPtr window, IntPtr data) {
            var title = new StringBuilder(512);
            GetWindowText(window, title, title.Capacity);
            if (!title.ToString().Contains("Taskey · Travel planner") &&
                !title.ToString().Contains("Taskey · Desktop agent")) return true;
            int pid;
            GetWindowThreadProcessId(window, out pid);
            try
            {
                if (!UsesTaskeyProfile(pid)) return true;
                found = true;
                // WM_CLOSE only for Taskey windows in the dedicated Edge profile.
                if (!PostMessage(window, 0x0010, IntPtr.Zero, IntPtr.Zero)) failed = true;
            }
            catch { failed = true; }
            return true;
        }, IntPtr.Zero);
        if (failed || !complete) throw new InvalidOperationException();
        return found;
    }

    private static int Main(string[] args)
    {
        try
        {
            if (args.Length != 1) return 1;
            string target = Path.GetFullPath(args[0]);
            int session = Process.GetCurrentProcess().SessionId;
            // An old version may have stopped its service but left the
            // disconnected app window behind. Retire that window as well.
            var processes = Process.GetProcessesByName("Taskey");
            if (processes.Length == 0) RequestClose();
            foreach (var app in processes)
            using (app)
            {
                try
                {
                    if (app.SessionId != session || app.HasExited) continue;
                    // Pin the handle before inspecting the executable, so PID
                    // reuse cannot redirect a shutdown to another process.
                    var handle = app.Handle;
                    if (!String.Equals(app.MainModule.FileName, target,
                                       StringComparison.OrdinalIgnoreCase)) continue;
                    RequestClose();
                    if (app.WaitForExit(9000)) continue;
                    // 1.0 and 1.1 have no shutdown channel. Only retire that
                    // installed backend after its windows have actually closed.
                    if (RequestClose()) return 2;
                    if (!app.HasExited) app.Kill();
                    if (!app.WaitForExit(4000)) return 3;
                }
                catch (InvalidOperationException) { if (!app.HasExited) return 4; }
                catch (System.ComponentModel.Win32Exception) { if (!app.HasExited) return 5; }
            }
            return 0;
        }
        catch { return 6; }
    }
}
