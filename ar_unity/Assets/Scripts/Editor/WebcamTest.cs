// Menu: OLIVE / Test webcam
// Diagnoses "Failed to get WebCam image!" from Vuforia: lists the cameras Unity can see, then opens each
// one at a few sizes and reports which size actually delivers frames. Use it with Play mode STOPPED.
using System.Collections.Generic;
using System.Text;
using UnityEditor;
using UnityEngine;

public static class WebcamTest
{
    static readonly Vector2Int[] Sizes = { new Vector2Int(640, 480), new Vector2Int(1280, 720), new Vector2Int(1920, 1080) };
    static Queue<(string device, Vector2Int size)> todo;
    static WebCamTexture tex;
    static double started;
    static StringBuilder report;

    [MenuItem("OLIVE/Test webcam")]
    public static void Run()
    {
        if (EditorApplication.isPlaying) { Debug.LogWarning("[WebcamTest] stop Play mode first"); return; }
        var devices = WebCamTexture.devices;
        report = new StringBuilder($"[WebcamTest] {devices.Length} camera(s) found:\n");
        todo = new Queue<(string, Vector2Int)>();
        foreach (var d in devices)
        {
            report.AppendLine($"  - \"{d.name}\" (front: {d.isFrontFacing})");
            foreach (var s in Sizes) todo.Enqueue((d.name, s));
        }
        if (devices.Length == 0) { Debug.LogError(report + "  No camera visible to Unity: check camera permission for Unity / Unity Hub."); return; }
        report.AppendLine("Results:");
        Next();
        EditorApplication.update += Tick;
    }

    static void Next()
    {
        if (tex != null) { tex.Stop(); Object.DestroyImmediate(tex); tex = null; }
        if (todo.Count == 0)
        {
            EditorApplication.update -= Tick;
            Debug.Log(report.ToString());
            return;
        }
        var (device, size) = todo.Peek();
        tex = new WebCamTexture(device, size.x, size.y, 30);
        tex.Play();
        started = EditorApplication.timeSinceStartup;
    }

    static void Tick()
    {
        if (tex == null) return;
        var (device, size) = todo.Peek();
        bool frames = tex.didUpdateThisFrame || (tex.isPlaying && tex.width > 16);
        double waited = EditorApplication.timeSinceStartup - started;
        if (frames || waited > 4)
        {
            report.AppendLine(frames
                ? $"  OK   \"{device}\" asked {size.x}x{size.y} -> got {tex.width}x{tex.height}"
                : $"  FAIL \"{device}\" asked {size.x}x{size.y} -> no frames in 4 s (playing: {tex.isPlaying})");
            todo.Dequeue();
            Next();
        }
    }
}
