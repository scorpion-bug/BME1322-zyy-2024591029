using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
[assembly: AssemblyTitle("PaperReader")]
[assembly: AssemblyProduct("PaperReader")]
class PaperReader {
    [STAThread] static void Main(){
        string root=AppDomain.CurrentDomain.BaseDirectory;
        var start=new ProcessStartInfo(Path.Combine(root,@"python\pythonw.exe"),"-B -X utf8 manage.py start");
        start.WorkingDirectory=root;
        start.UseShellExecute=false;
        start.CreateNoWindow=true;
        Process.Start(start);
    }
}
