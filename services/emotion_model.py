"""
Our facial-expression CNN (trained from scratch on FER-2013 by training/train_emotion.py).

Input : 1 x 48 x 48 grayscale face, values 0..1
Output: 7 logits  ->  EMOTIONS
Architecture: 4 VGG-style blocks (two 3x3 conv + BatchNorm + ReLU, max-pool, dropout),
then a 256-unit fully connected layer. About 5 M parameters.
"""
import torch
import torch.nn as nn

EMOTIONS = ["angry", "disgust", "fear", "happy", "sad", "surprise", "neutral"]  # FER-2013 label order


def block(cin, cout, drop):
    return nn.Sequential(
        nn.Conv2d(cin, cout, 3, padding=1, bias=False), nn.BatchNorm2d(cout), nn.ReLU(inplace=True),
        nn.Conv2d(cout, cout, 3, padding=1, bias=False), nn.BatchNorm2d(cout), nn.ReLU(inplace=True),
        nn.MaxPool2d(2), nn.Dropout(drop))


class EmotionCNN(nn.Module):
    def __init__(self, n_classes=7):
        super().__init__()
        self.features = nn.Sequential(block(1, 64, 0.1), block(64, 128, 0.2), block(128, 256, 0.25), block(256, 512, 0.3))
        self.head = nn.Sequential(nn.Flatten(), nn.Linear(512 * 3 * 3, 256), nn.BatchNorm1d(256), nn.ReLU(inplace=True),
                                  nn.Dropout(0.5), nn.Linear(256, n_classes))

    def forward(self, x):
        return self.head(self.features(x))


def load(path, device="cpu"):
    ck = torch.load(path, map_location=device, weights_only=False)
    m = EmotionCNN(len(ck.get("classes", EMOTIONS)))
    m.load_state_dict(ck["state_dict"])
    m.eval().to(device)
    return m, ck.get("classes", EMOTIONS)
