using System;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Windows.Forms;

namespace ExeCompile;

public sealed class MainForm : Form
{
    readonly TextBox zipPath = new() { Dock = DockStyle.Fill };
    readonly TextBox entryPoint = new() { Dock = DockStyle.Fill, PlaceholderText = "ex. MonProgramme.exe" };
    readonly Label status = new() { AutoSize = true, Text = "Choisis une archive ZIP." };
    readonly Button validate = new() { Text = "Préparer", AutoSize = true };

    public MainForm()
    {
        Text = "Exe-Compile — SYNORA Studios";
        StartPosition = FormStartPosition.CenterScreen;
        MinimumSize = new Size(720, 420);
        Width = 820;
        Height = 480;

        var title = new Label { Text = "Exe-Compile", Font = new Font("Segoe UI", 24, FontStyle.Bold), Dock = DockStyle.Top, Height = 58 };
        var intro = new Label { Text = "Prépare un projet ZIP pour un futur empaquetage Windows EXE. Cette version ne compile aucun binaire.", AutoSize = true, Dock = DockStyle.Top };

        var browse = new Button { Text = "Choisir…", AutoSize = true };
        browse.Click += (_, _) => ChooseZip();

        var table = new TableLayoutPanel { Dock = DockStyle.Top, AutoSize = true, ColumnCount = 3, Padding = new Padding(0, 20, 0, 0) };
        table.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 150));
        table.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        table.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        AddRow(table, "Archive ZIP", zipPath, browse);
        AddRow(table, "Point d’entrée", entryPoint, new Label());

        validate.Enabled = false;
        validate.Click += (_, _) => ValidateZip();

        var bottom = new FlowLayoutPanel { Dock = DockStyle.Top, AutoSize = true, Padding = new Padding(0, 24, 0, 0) };
        bottom.Controls.Add(validate);
        bottom.Controls.Add(status);

        Controls.Add(bottom);
        Controls.Add(table);
        Controls.Add(intro);
        Controls.Add(title);
    }

    static void AddRow(TableLayoutPanel table, string label, Control field, Control action)
    {
        int row = table.RowCount++;
        table.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        table.Controls.Add(new Label { Text = label, AutoSize = true, Anchor = AnchorStyles.Left, Padding = new Padding(0, 7, 0, 7) }, 0, row);
        table.Controls.Add(field, 1, row);
        table.Controls.Add(action, 2, row);
    }

    void ChooseZip()
    {
        using var dialog = new OpenFileDialog { Filter = "Archives ZIP (*.zip)|*.zip", Title = "Choisir une archive ZIP" };
        if (dialog.ShowDialog(this) != DialogResult.OK) return;

        zipPath.Text = dialog.FileName;
        try
        {
            using var archive = ZipFile.OpenRead(zipPath.Text);
            var files = archive.Entries.Where(e => !string.IsNullOrEmpty(e.Name)).ToList();
            var exe = files.FirstOrDefault(e => e.Name.EndsWith(".exe", StringComparison.OrdinalIgnoreCase));
            if (exe != null) entryPoint.Text = exe.FullName;
            validate.Enabled = files.Count > 0;
            status.Text = files.Count + " fichier(s) détecté(s).";
        }
        catch (Exception ex)
        {
            validate.Enabled = false;
            status.Text = "ZIP invalide : " + ex.Message;
        }
    }

    void ValidateZip()
    {
        try
        {
            using var archive = ZipFile.OpenRead(zipPath.Text);
            foreach (var entry in archive.Entries)
            {
                var path = entry.FullName.Replace('\\', '/');
                if (Path.IsPathRooted(path) || path.Split('/').Any(p => p == ".."))
                    throw new InvalidDataException("Chemin ZIP dangereux : " + entry.FullName);
            }

            status.Text = "Projet valide. Aucun EXE compilé.";
            MessageBox.Show(this, "Le projet ZIP est valide. La compilation du binaire sera ajoutée plus tard.", "Exe-Compile", MessageBoxButtons.OK, MessageBoxIcon.Information);
        }
        catch (Exception ex)
        {
            status.Text = "Validation échouée.";
            MessageBox.Show(this, ex.Message, "Erreur", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }
}