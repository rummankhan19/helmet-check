# Helmet entry check

Upload photos of construction workers before they enter the building. For each worker the app shows their picture, whether they are wearing a safety helmet, when they were checked, and why they may or may not go in.

## Setup (once)

    python3 -m venv .venv
    .venv/bin/pip install -r requirements.txt
    .venv/bin/python download_models.py

The last step downloads two pretrained models (about 209 MB).

## Run

    .venv/bin/python app.py

Open http://127.0.0.1:5050. Photos are processed on this computer and are not sent anywhere.

To try it, upload the five photos in `sample_photos`. Worker 3 has no helmet. Sources are in `sample_photos/CREDITS.md`.

## How it works

1. An RF-DETR model finds every person and head in the photo.
2. A DINOv2-based classifier scores each head from 0 (no helmet) to 1 (helmet).
3. Below 0.5 the worker is **not allowed**. From 0.7 they are **allowed**. In between, or if the head is not visible, a **supervisor must check**.
4. Each result is saved in `data/` with the worker's picture and a timestamp. "Stopped workers" lists everyone who did not pass, and the full log downloads as CSV. "Clear stopped workers" on that page permanently deletes those records and pictures; allowed workers stay in the log.

The timestamp is the time of the check. If the photo also records when it was taken, that is shown too.

## Limits

- In a small check on 22 Wikimedia Commons photos, all 16 clearly visible people without helmets were stopped. Of 21 helmet wearers, 18 were allowed, 1 was sent to a supervisor and 2 were wrongly stopped. Five of those wearers appear in two photos, and the model's training data also included Commons photos, so this is not a proper accuracy test.
- The model's authors report that it caught 85.7% of workers without helmets on one of their test sets. It sometimes mistakes caps, hoods and headscarves for helmets. Use it to support a supervisor, not to replace one.
- Workers are numbered in upload order, starting at "Worker 1" for each new upload. It does not recognise who a person is.
- It checks only helmets, not vests, boots or harnesses.
- There is no login, so it runs on this computer only. Delete the `data` folder to erase stored photos.

## Tests

    .venv/bin/python -m unittest discover tests

These use a stand-in detector and do not measure the model's accuracy.

## Credits

Models: [infra-intelligence/ppe-rfdetr-small](https://huggingface.co/infra-intelligence/ppe-rfdetr-small), Apache-2.0. They are pretrained; this project did not train them.
