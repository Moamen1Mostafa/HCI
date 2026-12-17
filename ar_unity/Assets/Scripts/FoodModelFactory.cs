// Builds simple stylised 3D dishes from Unity primitives (cylinders, spheres, cubes).
// Used when no imported 3D model prefab is assigned, so the AR demo works out of the box.
// Units: about 1 = the size of the dish; ARMenuController scales it to the table card.
using UnityEngine;

public static class FoodModelFactory
{
    static Material Mat(Color c, float smooth = 0.3f)
    {
        var shader = Shader.Find("Standard") ?? Shader.Find("Universal Render Pipeline/Lit");
        var m = new Material(shader) { color = c };
        if (m.HasProperty("_Glossiness")) m.SetFloat("_Glossiness", smooth);
        return m;
    }

    static GameObject Part(PrimitiveType t, Transform parent, Vector3 pos, Vector3 scale, Color c, float smooth = 0.3f)
    {
        var g = GameObject.CreatePrimitive(t);
        Object.Destroy(g.GetComponent<Collider>());
        g.transform.SetParent(parent, false);
        g.transform.localPosition = pos;
        g.transform.localScale = scale;
        g.GetComponent<Renderer>().material = Mat(c, smooth);
        return g;
    }

    static readonly Color Bun = new Color(0.80f, 0.52f, 0.25f), Patty = new Color(0.30f, 0.16f, 0.09f),
        Cheese = new Color(0.98f, 0.76f, 0.20f), Lettuce = new Color(0.36f, 0.66f, 0.25f), Tomato = new Color(0.85f, 0.20f, 0.15f),
        Plate = new Color(0.97f, 0.96f, 0.93f), Glass = new Color(0.85f, 0.92f, 0.95f), Orange = new Color(1.0f, 0.60f, 0.10f),
        Fry = new Color(0.98f, 0.80f, 0.35f), Red = new Color(0.75f, 0.12f, 0.12f), Choco = new Color(0.35f, 0.20f, 0.12f),
        Cream = new Color(0.98f, 0.94f, 0.86f), Coffee = new Color(0.25f, 0.13f, 0.07f), Terracotta = new Color(0.65f, 0.30f, 0.21f);

    public static GameObject Build(string model)
    {
        var root = new GameObject("Dish_" + model);
        var r = root.transform;
        Part(PrimitiveType.Cylinder, r, new Vector3(0, 0.01f, 0), new Vector3(1.2f, 0.02f, 1.2f), Plate, 0.6f); // plate
        switch (model)
        {
            case "burger":
                Part(PrimitiveType.Cylinder, r, new Vector3(0, 0.08f, 0), new Vector3(0.8f, 0.06f, 0.8f), Bun);
                Part(PrimitiveType.Cylinder, r, new Vector3(0, 0.16f, 0), new Vector3(0.85f, 0.05f, 0.85f), Patty);
                Part(PrimitiveType.Cube, r, new Vector3(0, 0.21f, 0), new Vector3(0.75f, 0.015f, 0.75f), Cheese);
                Part(PrimitiveType.Cylinder, r, new Vector3(0, 0.235f, 0), new Vector3(0.88f, 0.015f, 0.88f), Lettuce);
                Part(PrimitiveType.Cylinder, r, new Vector3(0, 0.26f, 0), new Vector3(0.7f, 0.02f, 0.7f), Tomato);
                var top = Part(PrimitiveType.Sphere, r, new Vector3(0, 0.30f, 0), new Vector3(0.82f, 0.32f, 0.82f), Bun);
                top.transform.localPosition = new Vector3(0, 0.32f, 0);
                break;
            case "juice":
                Part(PrimitiveType.Cylinder, r, new Vector3(0, 0.32f, 0), new Vector3(0.45f, 0.3f, 0.45f), Glass, 0.9f);
                Part(PrimitiveType.Cylinder, r, new Vector3(0, 0.28f, 0), new Vector3(0.40f, 0.25f, 0.40f), Orange, 0.7f);
                Part(PrimitiveType.Cylinder, r, new Vector3(0.18f, 0.62f, 0), new Vector3(0.22f, 0.02f, 0.22f), Orange);
                Part(PrimitiveType.Cylinder, r, new Vector3(-0.06f, 0.6f, 0.04f), new Vector3(0.03f, 0.22f, 0.03f), Terracotta);
                break;
            case "fries":
                Part(PrimitiveType.Cube, r, new Vector3(0, 0.2f, 0), new Vector3(0.5f, 0.35f, 0.35f), Red);
                for (int i = 0; i < 12; i++)
                {
                    var f = Part(PrimitiveType.Cube, r, new Vector3(-0.2f + 0.04f * i, 0.42f + 0.04f * (i % 3), -0.08f + 0.05f * (i % 4)),
                        new Vector3(0.05f, 0.35f, 0.05f), Fry);
                    f.transform.localRotation = Quaternion.Euler(0, 0, -10 + 4 * (i % 6));
                }
                break;
            case "icecream":
                Part(PrimitiveType.Cylinder, r, new Vector3(0, 0.15f, 0), new Vector3(0.6f, 0.12f, 0.6f), Glass, 0.9f);
                Part(PrimitiveType.Sphere, r, new Vector3(-0.1f, 0.33f, 0), Vector3.one * 0.32f, Cream);
                Part(PrimitiveType.Sphere, r, new Vector3(0.13f, 0.33f, 0.05f), Vector3.one * 0.3f, Choco);
                Part(PrimitiveType.Sphere, r, new Vector3(0.02f, 0.5f, 0), Vector3.one * 0.08f, Red);
                break;
            case "cake":
                Part(PrimitiveType.Cylinder, r, new Vector3(0, 0.12f, 0), new Vector3(0.8f, 0.1f, 0.8f), Cream);
                Part(PrimitiveType.Cylinder, r, new Vector3(0, 0.25f, 0), new Vector3(0.82f, 0.03f, 0.82f), Choco);
                Part(PrimitiveType.Cylinder, r, new Vector3(0, 0.3f, 0), new Vector3(0.8f, 0.05f, 0.8f), Bun);
                break;
            case "coffee":
                Part(PrimitiveType.Cylinder, r, new Vector3(0, 0.12f, 0), new Vector3(0.4f, 0.1f, 0.4f), Plate, 0.7f);
                Part(PrimitiveType.Cylinder, r, new Vector3(0, 0.21f, 0), new Vector3(0.34f, 0.005f, 0.34f), Coffee);
                Part(PrimitiveType.Capsule, r, new Vector3(0.25f, 0.13f, 0), new Vector3(0.06f, 0.08f, 0.06f), Plate);
                break;
            case "salad":
            case "bowl":
                Part(PrimitiveType.Sphere, r, new Vector3(0, 0.12f, 0), new Vector3(0.9f, 0.3f, 0.9f), Terracotta);
                Part(PrimitiveType.Cylinder, r, new Vector3(0, 0.22f, 0), new Vector3(0.75f, 0.02f, 0.75f), model == "salad" ? Lettuce : Cheese);
                for (int i = 0; i < 6; i++)
                    Part(PrimitiveType.Sphere, r, new Vector3(0.25f * Mathf.Cos(i), 0.26f, 0.25f * Mathf.Sin(i)), Vector3.one * 0.12f,
                        model == "salad" ? Tomato : Patty);
                break;
            case "chicken":
                var c = Part(PrimitiveType.Capsule, r, new Vector3(0, 0.15f, 0), new Vector3(0.45f, 0.35f, 0.45f), Bun);
                c.transform.localRotation = Quaternion.Euler(0, 0, 90);
                Part(PrimitiveType.Cylinder, r, new Vector3(0.45f, 0.1f, 0), new Vector3(0.06f, 0.12f, 0.06f), Cream);
                break;
            case "pancakes":
                for (int i = 0; i < 4; i++)
                    Part(PrimitiveType.Cylinder, r, new Vector3(0, 0.06f + 0.06f * i, 0), new Vector3(0.75f, 0.03f, 0.75f), Bun);
                Part(PrimitiveType.Cube, r, new Vector3(0, 0.32f, 0), new Vector3(0.18f, 0.04f, 0.18f), Cheese);
                break;
            default:
                Part(PrimitiveType.Sphere, r, new Vector3(0, 0.15f, 0), new Vector3(0.6f, 0.2f, 0.6f), Terracotta);
                break;
        }
        return root;
    }
}
