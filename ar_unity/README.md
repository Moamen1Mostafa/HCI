# OLIVE / TABLE — Unity + Vuforia AR app (rubric item 3)

Point a camera at the **table card**, and the dish the guest is looking at, or opened on the tablet, appears on the card in 3D with its name, price and the reason it is shown. The dish changes live because Unity is a socket client of the Python hub (Lab 4: C# `TcpClient` → Python server).

```
tablet / gaze / emotion ──► hub (Python) ── TCP :5000, JSON lines ──► HubClient.cs ──► ARMenuController.cs ──► 3D dish on the ImageTarget
```

## What's here

| File | What it does |
|---|---|
| `Assets/Scripts/HubClient.cs` | `TcpClient(host, 5000)` on a background thread, reads JSON lines, hands them to the main thread through a queue, reconnects every 2 s |
| `Assets/Scripts/ARMenuController.cs` | shows the requested dish (prefab, or a built-in model) on the card, spinning, with name / price / reason |
| `Assets/Scripts/FoodModelFactory.cs` | burger, juice, fries, ice cream, cake, coffee, bowl, salad, chicken and pancakes built from primitives, so no assets are needed |
| `Assets/Scripts/Editor/OliveSceneBuilder.cs` | menu **OLIVE → Set up AR scene**: does the Lab 9 steps for you |
| `TargetImages/olive_table_card.jpg` | the image target to upload to Vuforia (print `docs/print/olive_table_card_print.png` at A6) |

## Cloning this repo? Get the Vuforia package first

The project is already set up (scene, target database). Two things are not in git: the licence key (step 3) and
`Packages/com.ptc.vuforia.engine-11.4.4.tgz` (132 MB, over GitHub's 100 MB limit).

1. developer.vuforia.com → Downloads → *Vuforia Engine 11.4* for Unity → download `add-vuforia-package-11-4-4.unitypackage`.
2. Open `ar_unity/` in Unity Hub, then double-click the downloaded file → Import. It puts the `.tgz` into `Packages/`.
3. **Paste the licence key.** The key is *not* in git (the repo is public; a key pushed there can be copied by anyone).
   Get it privately from a teammate, or make your own: developer.vuforia.com → *Plan & licenses* → **Get Basic license**.
   In Unity: *Window → Vuforia Configuration* (or select `Assets/Resources/VuforiaConfiguration.asset`) → **App License Key** → paste.
   Then stop git from ever picking up your key (run once in the repo folder):
   `git update-index --skip-worktree ar_unity/Assets/Resources/VuforiaConfiguration.asset`
4. Open `Assets/OliveAR.unity` and press Play.

## Setup from scratch (once, about 20 minutes): same versions as Lab 9

1. **Unity Hub** (already installed) → Installs → Install Editor → **2021.3.5f1** (any 2021.3 LTS works).
2. **Vuforia account**: developer.vuforia.com → sign up → *Plan & licenses* → **Get Basic license** → copy the licence key.
3. **Target database**: *Target Manager* → **Add database** `OliveTable` (type Device) → **Add target**:
   - Type: Single Image
   - File: `ar_unity/TargetImages/olive_table_card.jpg`
   - Width: **0.1** (metres, the card's printed width)
   - Name: `olive_table_card`

   It should get 4–5 stars. Then **Download database** → Unity Editor → `OliveTable.unitypackage`.
4. **Unity project**: Unity Hub → New project → **3D (Core)** → location: this `ar_unity` folder. Unity keeps our `Assets/Scripts`. If Unity won't create a project in a non-empty folder, create it elsewhere and copy `Assets/Scripts` in.
5. **Import Vuforia 10.12.3**: download *Vuforia Engine for Unity* (`add-vuforia-package-10-12-3.unitypackage`) from developer.vuforia.com → Downloads, double-click it with the project open → Import. Then double-click `OliveTable.unitypackage` → Import.
6. Menu **OLIVE → Set up AR scene**. This deletes the Main Camera and creates the **AR Camera**, an **Image Target** and our **OliveAR** + **HubClient** objects.
7. Select **ARCamera** → *Open Vuforia Engine configuration* → paste the **App License Key**.
8. Select **ImageTarget** → Type **From Database** → Database **OliveTable** → Image Target **olive_table_card**.
9. *(Optional)* drag real food prefabs (CC0 Kenney Food Kit) into **OliveAR → ARMenuController → Prefabs** with model names `burger`, `juice`, `fries`, …
10. If Unity runs on another machine, select **HubClient** and set **Host** to the laptop's IP (printed by the hub at start-up).

## Run

1. `python run_all.py` on the laptop. The hub prints `AR server for Unity on tcp://0.0.0.0:5000`.
2. Press **Play** in Unity. The console shows `[HubClient] connected to hub` and the hub prints `Unity AR client connected`.
3. Show the printed card to the webcam: the default dish appears.
4. On the tablet, open a dish (or tap **View in AR**, look at a dish for 1.5 s, or lift the card in front of the YOLO camera). The AR dish changes within a frame.

Test the socket without Unity: `python -m tests.smoke_live` connects to port 5000 exactly as Unity does.

**No Unity at hand?** Open `http://localhost:8000/ar.html` (web AR fallback, AR.js) and show the card's black marker to the webcam.
