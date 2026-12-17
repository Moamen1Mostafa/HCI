// OLIVE / TABLE — shows the dish the hub asks for on top of the Vuforia Image Target (the table card).
//
// Put this on an empty GameObject that is a CHILD of the ImageTarget (Lab 9: ImageTarget -> 3D object).
// For every model name ("burger", "juice", ...) you can drag a real 3D model prefab into
// `prefabs` (see ASSETS_LICENSES.md for the free CC0 models we used). If a model has no prefab,
// FoodModelFactory builds a simple stylised one from Unity primitives so the demo always works.
using System;
using System.Collections.Generic;
using UnityEngine;

public class ARMenuController : MonoBehaviour
{
    [Serializable]
    public class ModelPrefab { public string model; public GameObject prefab; public float scale = 1f; }

    public List<ModelPrefab> prefabs = new List<ModelPrefab>();
    public float spinDegreesPerSecond = 30f;
    public float modelSize = 0.09f;          // metres on the card (table card is ~0.1 m wide)
    public TextMesh title;                    // dish name
    public TextMesh subtitle;                 // price + reason ("You looked at it")
    public string startWith = "burger";

    GameObject current;
    string currentItem;
    float popT;

    void Start()
    {
        if (title == null) title = MakeText("Title", new Vector3(0, 0.002f, -0.065f), 0.010f, new Color(0.09f, 0.24f, 0.2f));
        if (subtitle == null) subtitle = MakeText("Subtitle", new Vector3(0, 0.002f, -0.08f), 0.006f, new Color(0.65f, 0.3f, 0.21f));
        Show(new ArMessage { item_id = "preview", name = "OLIVE / TABLE", model = startWith, why = "Open a dish on the tablet", price = 0 });
    }

    TextMesh MakeText(string n, Vector3 pos, float size, Color c)
    {
        var go = new GameObject(n);
        go.transform.SetParent(transform, false);
        go.transform.localPosition = pos;
        go.transform.localRotation = Quaternion.Euler(90, 0, 0); // lie flat on the card
        var t = go.AddComponent<TextMesh>();
        t.anchor = TextAnchor.MiddleCenter;
        t.alignment = TextAlignment.Center;
        t.characterSize = size;
        t.fontSize = 64;
        t.color = c;
        return t;
    }

    public void Show(ArMessage m)
    {
        if (m.item_id == currentItem && current != null) return;
        currentItem = m.item_id;
        if (current != null) Destroy(current);

        var entry = prefabs.Find(p => p.model == m.model && p.prefab != null);
        if (entry != null)
        {
            current = Instantiate(entry.prefab, transform);
            current.transform.localScale = Vector3.one * entry.scale;
        }
        else
        {
            current = FoodModelFactory.Build(m.model);
            current.transform.SetParent(transform, false);
            current.transform.localScale = Vector3.one * modelSize;
        }
        current.transform.localPosition = new Vector3(0, 0.0f, 0.01f);
        popT = 0f;

        if (title != null) title.text = m.name;
        if (subtitle != null)
            subtitle.text = (m.price > 0 ? (m.currency ?? "EGP") + " " + m.price + "  ·  " : "") + (m.why ?? "");
        Debug.Log("[AR] showing " + m.name + " (" + m.model + ")");
    }

    void Update()
    {
        if (current == null) return;
        current.transform.Rotate(0, spinDegreesPerSecond * Time.deltaTime, 0, Space.Self);
        if (popT < 1f)  // small "pop" animation as feedback that the dish changed
        {
            popT = Mathf.Min(1f, popT + Time.deltaTime * 3f);
            float s = Mathf.Sin(popT * Mathf.PI * 0.5f);
            current.transform.localPosition = new Vector3(0, 0.03f * (1 - s), 0.01f);
        }
    }
}
