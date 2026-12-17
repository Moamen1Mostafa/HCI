// OLIVE / TABLE — Unity side of the socket connection (Lab 4: C# TcpClient <-> Python server).
//
// The Python hub (hub/hub_phase4.py) runs a TCP server on port 5000. This client connects,
// reads newline-terminated JSON messages on a background thread (like the lab's
// CSharpClient.recieveMessage loop) and hands them to the main Unity thread through a
// thread-safe queue, because Unity objects may only be touched on the main thread.
//
//   hub -> Unity:  {"type":"ar_show","item_id":"m1","name":"House burger","price":280,
//                   "currency":"EGP","model":"burger","why":"You looked at it","emotion":"happy"}
using System;
using System.Collections.Concurrent;
using System.Net.Sockets;
using System.Text;
using System.Threading;
using UnityEngine;

[Serializable]
public class ArMessage
{
    public string type;
    public string item_id;
    public string name;
    public int price;
    public string currency;
    public string model;
    public string why;
    public string emotion;
}

public class HubClient : MonoBehaviour
{
    [Tooltip("IP of the laptop running python run_all.py (127.0.0.1 when Unity runs on the same laptop)")]
    public string host = "127.0.0.1";
    public int port = 5000;
    public ARMenuController controller;

    public bool Connected { get; private set; }
    readonly ConcurrentQueue<ArMessage> inbox = new ConcurrentQueue<ArMessage>();
    Thread thread;
    volatile bool running;
    TcpClient client;

    void Start()
    {
        running = true;
        thread = new Thread(ReceiveLoop) { IsBackground = true };
        thread.Start();
    }

    void ReceiveLoop()
    {
        while (running)
        {
            try
            {
                client = new TcpClient(host, port);          // same call as the lab's connectToSocket()
                NetworkStream stream = client.GetStream();
                Connected = true;
                Debug.Log("[HubClient] connected to hub " + host + ":" + port);
                byte[] hello = Encoding.UTF8.GetBytes("{\"type\":\"hello\",\"module\":\"unity-ar\"}\n");
                stream.Write(hello, 0, hello.Length);

                var buffer = new byte[4096];
                var line = new StringBuilder();
                while (running)
                {
                    int n = stream.Read(buffer, 0, buffer.Length); // blocks, like recieveMessage()
                    if (n <= 0) break;
                    line.Append(Encoding.UTF8.GetString(buffer, 0, n));
                    string all = line.ToString();
                    int nl;
                    while ((nl = all.IndexOf('\n')) >= 0)       // JSON lines framing (common/protocol.py)
                    {
                        string json = all.Substring(0, nl).Trim();
                        all = all.Substring(nl + 1);
                        if (json.Length > 0)
                        {
                            try { inbox.Enqueue(JsonUtility.FromJson<ArMessage>(json)); }
                            catch (Exception e) { Debug.LogWarning("[HubClient] bad message: " + e.Message); }
                        }
                    }
                    line.Clear().Append(all);
                }
            }
            catch (Exception e)
            {
                if (running) Debug.Log("[HubClient] hub not reachable (" + e.Message + "), retrying in 2 s");
            }
            Connected = false;
            try { client?.Close(); } catch { }
            if (running) Thread.Sleep(2000);
        }
    }

    void Update()
    {
        while (inbox.TryDequeue(out ArMessage m))
        {
            if (m != null && m.type == "ar_show" && controller != null) controller.Show(m);
        }
    }

    void OnDestroy()
    {
        running = false;
        try { client?.Close(); } catch { }
    }
}
