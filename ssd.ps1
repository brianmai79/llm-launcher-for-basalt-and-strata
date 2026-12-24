param([string]$File, [double]$Seconds = 4)
# Letture senza cache di Windows (FILE_FLAG_NO_BUFFERING): misura il disco, non la RAM. Non scrive niente.
$ErrorActionPreference = 'Stop'
Add-Type -TypeDefinition @'
using System; using System.Runtime.InteropServices; using System.Threading; using System.Diagnostics;
public static class SsdBench {
  [DllImport("kernel32.dll", SetLastError=true, CharSet=CharSet.Unicode)] static extern IntPtr CreateFileW(string n, uint a, uint s, IntPtr sec, uint c, uint f, IntPtr t);
  [DllImport("kernel32.dll", SetLastError=true)] static extern bool ReadFile(IntPtr h, IntPtr b, uint n, out uint r, IntPtr o);
  [DllImport("kernel32.dll", SetLastError=true)] static extern bool SetFilePointerEx(IntPtr h, long d, IntPtr np, uint m);
  [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr h);
  [DllImport("kernel32.dll")] static extern IntPtr VirtualAlloc(IntPtr a, UIntPtr s, uint t, uint p);
  [DllImport("kernel32.dll")] static extern bool VirtualFree(IntPtr a, UIntPtr s, uint t);
  public static double Run(string path, long length, int block, int threads, bool random, double seconds) {
    long total = 0; int failed = 0; var sw = Stopwatch.StartNew(); var ts = new Thread[threads];
    for (int t = 0; t < threads; t++) { int id = t; ts[t] = new Thread(() => {
      IntPtr h = CreateFileW(path, 0x80000000, 3, IntPtr.Zero, 3, 0x20000000, IntPtr.Zero);
      if (h == new IntPtr(-1)) { Interlocked.Exchange(ref failed, Marshal.GetLastWin32Error()); return; }
      IntPtr buf = VirtualAlloc(IntPtr.Zero, (UIntPtr)(uint)block, 0x3000, 4);
      var rnd = new Random(1234 + id); long blocks = length / block, band = blocks / threads, next = band * id;
      while (sw.Elapsed.TotalSeconds < seconds) {
        long b = random ? (long)(rnd.NextDouble() * (blocks - 1)) : next++;
        if (!random && next >= band * (id + 1)) next = band * id;
        SetFilePointerEx(h, b * block, IntPtr.Zero, 0); uint r;
        if (!ReadFile(h, buf, (uint)block, out r, IntPtr.Zero)) { Interlocked.Exchange(ref failed, Marshal.GetLastWin32Error()); break; }
        Interlocked.Add(ref total, r);
      }
      VirtualFree(buf, UIntPtr.Zero, 0x8000); CloseHandle(h); }); ts[t].Start(); }
    foreach (var th in ts) th.Join();
    if (failed != 0) throw new Exception("lettura non riuscita, errore di Windows " + failed);
    return total / sw.Elapsed.TotalSeconds / 1e9;
  }
}
'@
$length = (Get-Item -LiteralPath $File).Length
$inv = [Globalization.CultureInfo]::InvariantCulture
foreach ($t in @(@(8MB, 4, $false), @(2MB, 8, $true), @(64KB, 32, $true), @(4KB, 32, $true))) {
  [SsdBench]::Run($File, $length, $t[0], $t[1], $t[2], $Seconds).ToString('0.000', $inv)
}
