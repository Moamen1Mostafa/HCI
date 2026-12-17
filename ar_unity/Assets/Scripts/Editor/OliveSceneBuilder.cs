// Menu: OLIVE / Set up AR scene
// Does the Lab 9 steps for you after the Vuforia package is imported:
//   GameObject -> Vuforia Engine -> AR Camera
//   GameObject -> Vuforia Engine -> Image Target   (then choose our database + target in the Inspector)
//   + the OLIVE objects: HubClient (socket to the Python hub) and ARMenuController under the Image Target.
using UnityEditor;
using UnityEngine;

public static class OliveSceneBuilder
{
    [MenuItem("OLIVE/Set up AR scene")]
    public static void Build()
    {
        // remove the default Main Camera (Lab 9: "delete all objects except the light")
        var main = GameObject.Find("Main Camera");
        if (main != null) Object.DestroyImmediate(main);

        bool cam = GameObject.Find("ARCamera") != null || EditorApplication.ExecuteMenuItem("GameObject/Vuforia Engine/AR Camera");
        GameObject target = GameObject.Find("ImageTarget");
        if (target == null && EditorApplication.ExecuteMenuItem("GameObject/Vuforia Engine/Image Target"))
            target = Selection.activeGameObject ?? GameObject.Find("ImageTarget");

        if (!cam || target == null)
        {
            EditorUtility.DisplayDialog("OLIVE AR",
                "Vuforia Engine is not imported yet. Import the Vuforia 10.12 package first (see ar_unity/README.md), then run OLIVE > Set up AR scene again.\n\n" +
                "Creating the OLIVE objects without Vuforia so you can test the socket in Play mode.", "OK");
            target = target ?? new GameObject("ImageTarget (no Vuforia)");
            if (Camera.main == null)
            {
                var c = new GameObject("Preview Camera", typeof(Camera));
                c.tag = "MainCamera";
                c.transform.position = new Vector3(0, 0.25f, -0.25f);
                c.transform.LookAt(Vector3.zero);
            }
        }

        var menu = GameObject.Find("OliveAR") ?? new GameObject("OliveAR");
        menu.transform.SetParent(target.transform, false);
        var ctrl = menu.GetComponent<ARMenuController>() ?? menu.AddComponent<ARMenuController>();

        var hub = GameObject.Find("HubClient") ?? new GameObject("HubClient");
        var client = hub.GetComponent<HubClient>() ?? hub.AddComponent<HubClient>();
        client.controller = ctrl;

        Selection.activeGameObject = target;
        Debug.Log("[OLIVE] AR scene ready. Select ImageTarget > Database = OliveTable, Image Target = olive_table_card. Press Play, then open a dish on the tablet.");
    }
}
