# Add a project

## Open the form

- **Windows** — Get a local checkout of `fusion360-projects`. If Python isn’t installed, install it once from [python.org](https://www.python.org/downloads/windows/). Then open `tools/add-project` in Explorer and double-click **Add Fusion Project.pyw**. You can create a desktop shortcut to that file. If Explorer asks which app to use, choose the windowed Python launcher.
- **Linux** — Open your existing **Add Fusion Project** desktop shortcut. For a new checkout, point a desktop shortcut at `/usr/bin/python3` with the full path to `tools/add-project/app.py` as its argument.

The app opens in your default browser and uses only Python’s standard library. It locates the portfolio relative to the launcher. Select **Close app** when you’re done.

## Add a model

1. Enter the project name and choose a STEP export, an STL export, and a JPEG, PNG, or WebP render.
2. Enter a gallery caption and an overview. Design notes and an image description are optional.
3. Select **Add to gallery**. The app writes the project README, creates the cover and thumbnail, and adds a card to the root README.

To draft the write-up, expand **Draft with Gemini** and paste a key from [Google AI Studio](https://aistudio.google.com/apikey). Selecting **Generate draft** sends the render and your current text to Gemini. The key stays in the form for the current tab. You can review or edit the draft before saving.

The app writes to your local checkout. When you’re ready to publish, commit and push the changes with your usual Git client. You can do this through a graphical client such as GitHub Desktop.
