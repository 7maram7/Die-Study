# Die Study

**A free Mac app that helps numismatists find which coins were struck from the same dies, using photos.**

### [📖 Instructions with pictures](https://7maram7.github.io/Die-Study/)  ·  [⬇️ Download the app](../../releases/latest)

You choose a folder of coin photos. The app compares every coin with every other, on both sides, and proposes the dies. You check the proposals with overlay and blink, and decide. Then the same study shows you die links, the likely sequence of the dies, and estimates of how many dies there were.

![The main window: dies on the left, the coins of a die in the middle, two coins laid over each other on the right](https://7maram7.github.io/Die-Study/images/overlay-wide.jpg)

*A real study: 79 billon deniers of Levon V, king of Cilician Armenia (1374–1375).*

## What you can do with it

| | |
|---|---|
| **Find the dies** | Proposals for obverse and reverse dies, and a list of the places where the app is not sure. |
| **Compare two coins** | Side by side, overlay or blink. The coins are turned and sized to fit each other. |
| **Handle the special cases** | Re-engraved dies, one coin in several photos, photos with the sides swapped. |
| **Stages** | Sort the coins of one die by a crack, a repair or a re-cut. |
| **Sequence** | The likely order of the obverse dies, from the reverse dies they share. |
| **Links** | Network, diagonal table and die-link diagram, with die estimates and coverage (after Esty). |
| **Export** | Photos sorted into folders by die, tables (CSV) and charts (PNG, SVG, PDF). |

**Blink** makes the difference visible: with one die the letters stand still, with two dies they jump.

![Two pairs of coins blinking: one die on the left, two dies on the right](https://7maram7.github.io/Die-Study/images/blink.gif)

![The die-link network with photos](https://7maram7.github.io/Die-Study/images/network-photos.jpg)

Everything runs on your Mac. No photo is uploaded, no account is needed, and there are no costs.

## How well does it work?

The app counts details that lie in the same places on two coins, and compares that with the next best die. Measured on 3,179 answers in ten studies, most of them of silver coins:

| The app says | It was the same die |
|---|---|
| Strong match | 99 of 100 |
| Possible match | about 1 in 3 or 4 |
| Weak match | fewer than 1 in 10 |

A hard case, coin by coin: in the study shown here (small, worn billon coins), half of the 28 obverse dies were right in the app’s first proposal, with all their coins. The rest was decided by eye. The instructions tell more under *A real study*.

Be careful with worn coins, very small photos, and simple designs in which different dies look nearly alike. The app proposes; it does not replace your eyes.

Rough times on a Mac with an M4 chip, both sides: 50 coins in half a minute, 200 in 8 minutes, 500 in three quarters of an hour. You can pause and continue another day.

## Install

You need a Mac with an Apple chip (M1 or newer) and macOS 26 or newer.

1. Download `Die-Study-Mac.zip` from [Releases](../../releases/latest) and double-click it.
2. Drag **Die Study** into your Applications folder and open it.
3. The first time, the Mac says that it cannot check the app, because its maker is not registered with Apple. Click **Done**, open **System Settings › Privacy & Security**, scroll down and click **Open Anyway**.
4. If the Mac asks whether Die Study may open files in a folder, click **Allow**. Otherwise the app cannot see your photos.

An older macOS, or you prefer to run the code yourself? See [Run it from the source code](#run-it-from-the-source-code).

## Try it in ten minutes

1. Download `Example-coins.zip` from [Releases](../../releases/latest) (46 invented coins; also in [examples](examples)).
2. In Die Study, click **New study**, choose the folder **Example coins** and click **Start**.
3. Follow *Quick start with example coins* in the instructions (in the app: **Study › Instructions**). The right answers are there too.

## Your photos

- Both sides in one photo: obverse on the left, reverse on the right.
- Or one photo for each side: `coin-12o.jpg` and `coin-12r.jpg`, or folders called `OBVs` and `REVs`.
- Or one side only. All of these can be mixed.
- **Subfolders come in too**: every photo in the folder you choose and in all the folders inside it. Give every coin its own file name, also across folders.
- You can move and rename photos later; the app follows them.
- Reads jpg, png, tif and webp.

## Instructions

Everything is explained with pictures: in the app under **Study › Instructions**, or [on this web page](https://7maram7.github.io/Die-Study/). To read them without internet, download `Die-Study-Instructions.html` from [Releases](../../releases/latest).

## Feedback

This is a first version. If you try it with your own coins, please [tell us how it went](../../issues/new/choose) (this needs a free GitHub account), above all where you got stuck. Please do not post photos that you may not share.

## Run it from the source code

This should also work on versions of macOS that are older than the ready-made app needs, but it has not been tested there yet. It still takes an Apple chip.

Download this repository (green button **Code › Download ZIP**), open Terminal and go to its folder. The first command needs [Homebrew](https://brew.sh).

```bash
brew install python@3.12 python-tk@3.12
```
```bash
bash setup_env.sh
```
```bash
.venv/bin/python -m diestudy.app
```

`setup_env.sh` downloads the libraries in [requirements.txt](requirements.txt). To check that all is well, `.venv/bin/python tests/check_examples.py` runs a study of the example coins and compares it with the known answers. `bash build/build.sh` builds the app and installs it in Applications.

| Folder | What is in it |
|---|---|
| `diestudy` | the app |
| `docs` | the instructions |
| `examples` | the invented coins, the program that draws them, and the true dies |
| `tests` | the check with the example coins |
| `build` | makes the Mac app |

## Method and credits

The idea of counting matching details between coins and grouping them into dies follows C. Cornet, H. Aumaître, R. Besançon, J. Olivier, T. Faucher and H. Le Borgne, [Automatic Die Studies for Ancient Numismatics](https://arxiv.org/abs/2407.20876) (2024). The estimates of dies and coverage follow W. W. Esty.

Built with [XFeat](https://github.com/verlab/accelerated_features), [LoFTR](https://github.com/zju3dv/LoFTR), [Kornia](https://kornia.org), [PyTorch](https://pytorch.org), [OpenCV](https://opencv.org), Pillow, NumPy, SciPy, scikit-learn, scikit-network, Python and Tcl/Tk. Their licences are in the app under **Study › Credits**.

To cite Die Study, use **Cite this repository** on the right of this page.

## Licence

© 2026 Aram Manasaryan  
Published by ANRO, Armenian Numismatic Research Organization

Free software under the [GNU General Public License, version 3](LICENSE) or later. You may use, share and change it; if you share a changed version, share its code too. It comes without any warranty.

The photos of real coins in the pictures are shown with permission. They belong to their owners and are not covered by this licence. The [example coins](examples) are invented and free to use.
