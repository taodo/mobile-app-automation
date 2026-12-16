# Place the visible window started by this invocation inside its monitor's work area.
param(
    [Parameter(Mandatory)][int]$LauncherPid,
    [Parameter(Mandatory)][string]$WindowTitle
)

if (-not ('MdaEmulatorWindow' -as [type])) {
    Add-Type @'
using System;
using System.ComponentModel;
using System.Runtime.InteropServices;

public static class MdaEmulatorWindow {
    [StructLayout(LayoutKind.Sequential)]
    private struct Rect { public int Left, Top, Right, Bottom; }

    [StructLayout(LayoutKind.Sequential)]
    private struct MonitorInfo {
        public int Size;
        public Rect Display, Work;
        public int Flags;
    }

    [DllImport("user32.dll")]
    private static extern IntPtr SetThreadDpiAwarenessContext(IntPtr context);
    [DllImport("user32.dll")]
    private static extern bool IsIconic(IntPtr window);
    [DllImport("user32.dll")]
    private static extern bool IsZoomed(IntPtr window);
    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool GetWindowRect(IntPtr window, out Rect rect);
    [DllImport("user32.dll")]
    private static extern IntPtr MonitorFromWindow(IntPtr window, uint flags);
    [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern bool GetMonitorInfo(IntPtr monitor, ref MonitorInfo info);
    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool SetWindowPos(IntPtr window, IntPtr after, int x, int y,
        int width, int height, uint flags);

    public static string FitToWorkArea(IntPtr window) {
        IntPtr previous = SetThreadDpiAwarenessContext(new IntPtr(-4)); // Per-monitor v2
        if (previous == IntPtr.Zero) throw new Win32Exception();
        try {
            if (IsIconic(window) || IsZoomed(window)) return null;
            Rect rect;
            if (!GetWindowRect(window, out rect)) throw new Win32Exception();
            MonitorInfo monitor = new MonitorInfo { Size = Marshal.SizeOf(typeof(MonitorInfo)) };
            if (!GetMonitorInfo(MonitorFromWindow(window, 2), ref monitor)) throw new Win32Exception();
            Rect work = monitor.Work;
            if (rect.Left >= work.Left && rect.Top >= work.Top &&
                rect.Right <= work.Right && rect.Bottom <= work.Bottom) return null;

            int width = rect.Right - rect.Left;
            int height = rect.Bottom - rect.Top;
            double scale = Math.Min(1.0, Math.Min(
                (double)(work.Right - work.Left) / width,
                (double)(work.Bottom - work.Top) / height));
            width = Math.Max(1, (int)(width * scale));
            height = Math.Max(1, (int)(height * scale));
            int x = Math.Min(Math.Max(work.Left, rect.Left), work.Right - width);
            int y = Math.Min(Math.Max(work.Top, rect.Top), work.Bottom - height);
            const uint NoZOrder = 0x0004, NoActivate = 0x0010;
            if (!SetWindowPos(window, IntPtr.Zero, x, y, width, height, NoZOrder | NoActivate))
                throw new Win32Exception();
            return String.Format("Emulator window moved ({0},{1}) -> ({2},{3}), size {4}x{5}.",
                rect.Left, rect.Top, x, y, width, height);
        } finally {
            SetThreadDpiAwarenessContext(previous);
        }
    }
}
'@
}

$deadline = (Get-Date).AddSeconds(5)
do {
    foreach ($window in Get-Process -Name 'qemu-system-*', 'emulator' -ErrorAction SilentlyContinue) {
        if (-not $window.MainWindowHandle -or $window.MainWindowTitle -ne $WindowTitle) { continue }
        $owner = Get-CimInstance Win32_Process -Filter "ProcessId=$($window.Id)"
        while ($owner -and $owner.ProcessId -ne $LauncherPid) {
            $parent = Get-CimInstance Win32_Process -Filter "ProcessId=$($owner.ParentProcessId)"
            if (-not $parent -or $parent.CreationDate -gt $owner.CreationDate) { break }
            $owner = $parent
        }
        if ($owner -and $owner.ProcessId -eq $LauncherPid) {
            $message = [MdaEmulatorWindow]::FitToWorkArea($window.MainWindowHandle)
            if ($message) { Write-Host $message }
            return
        }
    }
    Start-Sleep -Milliseconds 200
} while ((Get-Date) -lt $deadline)
Write-Warning "Could not find the newly launched emulator window: $WindowTitle"
