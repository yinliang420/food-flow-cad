using ACadSharp;
using ACadSharp.IO;
using System.Text;
using System.Text.Json;

Encoding.RegisterProvider(CodePagesEncodingProvider.Instance);
if (args.Length != 2 || File.Exists(args[1]))
    throw new ArgumentException("Expected an input drawing and an unused output path.");
var readDwg = Path.GetExtension(args[0]).Equals(".dwg", StringComparison.OrdinalIgnoreCase);
if (!Path.GetExtension(args[1]).Equals(readDwg ? ".dxf" : ".dwg", StringComparison.OrdinalIgnoreCase))
    throw new ArgumentException("Expected DWG to DXF or DXF to DWG.");

var doc = readDwg ? DwgReader.Read(args[0]) : DxfReader.Read(args[0]);
var counts = doc.Entities.GroupBy(e => e.ObjectName).ToDictionary(g => g.Key, g => g.Count());
Console.WriteLine(JsonSerializer.Serialize(new { version = doc.Header.Version.ToString(), counts }));
if (readDwg)
    DxfWriter.Write(args[1], doc, false);
else
    DwgWriter.Write(args[1], doc);
