# Helmet entry check: architecture

The app checks uploaded photos of workers and decides who may enter the building. Everything runs on one computer. It needs no API key, and photos are not sent anywhere.

## How one photo is checked

```mermaid
flowchart TD
    A["Upload worker photos<br/>HTML, CSS, JavaScript"] --> B["Receive the photos<br/>Flask, in app.py"]
    B --> C["Open and prepare photo<br/>Pillow and NumPy"]
    C --> D["Find people and heads<br/>RF-DETR on ONNX Runtime"]
    D --> E["Match heads to people<br/>Python, in detector.py"]
    E -->|Head found| F["Score each head, 0 to 1<br/>DINOv2 + SVM on ONNX Runtime"]
    E -->|No clear head| I
    F -->|0.7 or more| G["Allowed"]
    F -->|Below 0.5| H["Not allowed"]
    F -->|0.5 up to 0.7| I["Supervisor check"]
    G --> J["Save result and picture<br/>SQLite and Pillow"]
    H --> J
    I --> J
    J --> K["Show the results page<br/>Flask and HTML"]

    classDef ai fill:#CECBF6,stroke:#534AB7,color:#26215C
    classDef ok fill:#C0DD97,stroke:#3B6D11,color:#173404
    classDef stop fill:#F7C1C1,stroke:#A32D2D,color:#501313
    classDef check fill:#FAC775,stroke:#854F0B,color:#412402
    class D,F ai
    class G ok
    class H stop
    class I check
```

Purple boxes are the AI models. A file that cannot be read, or a photo with no people, also goes to "Supervisor check".

## Decision rules

| Helmet score | Result |
|---|---|
| 0.7 or more | Allowed |
| 0.5 up to 0.7 | Supervisor check |
| Below 0.5 | Not allowed |
| No clear head | Supervisor check |

The score needed to allow entry is set higher because letting in someone without a helmet is the more dangerous mistake.

## Project structure

```text
helmet-check/
│
├── app.py                    The main app
│   ├── Flask                 receives uploads, shows pages
│   ├── Pillow                opens photos, crops, draws the box
│   ├── SQLite                saves every check
│   └── Writes the reason, time and CSV log
│
├── detector.py               The detection logic
│   ├── NumPy                 turns photos into numbers
│   ├── ONNX Runtime          runs both AI models
│   ├── Matches each head to a person
│   └── Decides: allowed / not allowed / supervisor
│
├── models/                   The AI (pretrained)
│   ├── ppe_rfdetr_small_v1   finds people and heads
│   └── ppe_head_cls_v1       scores each head for a helmet
│
├── templates/index.html      The design (HTML, CSS, JavaScript)
│
├── data/                     Saved results
│   ├── checks.db             records
│   └── images/               worker pictures
│
├── tests/test_app.py         Automatic tests
├── sample_photos/            Demo photos and credits
├── download_models.py        Downloads and verifies the models
├── requirements.txt          Packages to install
└── README.md                 Setup, usage and limits
```

## Models

Both are pretrained models from [infra-intelligence/ppe-rfdetr-small](https://huggingface.co/infra-intelligence/ppe-rfdetr-small) (Apache-2.0). They were not trained as part of this project.
