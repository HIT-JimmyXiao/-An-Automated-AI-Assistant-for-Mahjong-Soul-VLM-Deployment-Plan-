// Optional Windows GUI launcher. Compile into RiichiDesk.exe in the repository root.
using System;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Windows.Forms;
using System.Reflection;

[assembly: AssemblyTitle("RiichiDesk")]
[assembly: AssemblyProduct("RiichiDesk")]

internal static class Launcher {
    [STAThread]
    static void Main(string[] args) {
        try {
            string root = AppDomain.CurrentDomain.BaseDirectory;
            string script = Path.Combine(root, "src", "app.py");
            string python = Path.Combine(root, ".venv", "Scripts", "pythonw.exe");
            if (!File.Exists(python) || !File.Exists(script)) {
                throw new FileNotFoundException("Create .venv and install dependencies first. See README_EN.md.\n请先按 README.md 创建 .venv 并安装依赖。");
            }
            var argv = new StringBuilder("-B -s \"").Append(script).Append("\"");
            foreach (string arg in args) {
                if (arg.Contains("\"")) throw new ArgumentException("Invalid quote in argument.");
                argv.Append(" \"").Append(arg).Append("\"");
            }
            var info = new ProcessStartInfo(python, argv.ToString());
            info.WorkingDirectory = root;
            info.UseShellExecute = false;
            info.CreateNoWindow = true;
            info.EnvironmentVariables.Remove("PYTHONHOME");
            info.EnvironmentVariables.Remove("PYTHONPATH");
            info.EnvironmentVariables["PYTHONUTF8"] = "1";
            using (Process child = Process.Start(info)) {
                child.WaitForExit();
                if (child.ExitCode != 0)
                    throw new Exception("RiichiDesk exited with code " + child.ExitCode + ". Run .venv\\Scripts\\python.exe src\\app.py for details.");
            }
        } catch (Exception error) {
            MessageBox.Show(error.Message, "RiichiDesk", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }
}
