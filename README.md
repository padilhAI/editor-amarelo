<h1><img src="docs/banner.png" alt="editor-amarelo: raw talking-head video in, finished 9:16 reels out. A Claude Code agent that picks the cuts, reframes, animates captions and checks every frame."></h1>

A Claude Code agent and the command-line tool it drives to turn a raw talking-head video (2 minutes or 40) into finished 9:16 reels with animated captions, then check every frame before delivery.

Code, messages and the manual are in Portuguese; this page is the English summary.

## How it works

![Flow: raw video, transcribe, pick the cuts, reframe and render, check, finished reel. A cut that fails the check goes back to the agent, which fixes the edit and renders again.](docs/how-it-works.png)

1. **Transcribe** the video (Deepgram) and write a timed text the agent reads.
2. **Pick the cuts.** The agent reads the transcript and writes `cortes.json`: which passages make a reel, with stutters and silences removed. The tool warns when a cut ends mid-sentence or when the camera lost focus in a chosen passage (sharpness of the face in the source, against the cut's own median).
3. **Reframe to 9:16** with face tracking (YuNet + OpenCV), and convert iPhone HDR to SDR so colour does not wash out.
4. **Render captions and graphics** in headless Chrome, frame by frame, joined with FFmpeg. Two styles share the same engine: *amarelo* (word blocks, cards, pauses) and *laranja* (wide blocks, cards, B-roll from a folder or from the recording itself).
5. **Check before delivery.** Every caption word is matched against the audio (missing, late or outside the safe area fails the cut), and a final verifier (`verificar-final/`) rejects black bars, shaky framing, frozen frames, long pauses, clipped audio and a black opening. A cut that fails is not delivered.

The agent instructions (`agente/editor-amarelo.md`) say what it does and what it never does: it does not publish, does not invent words that were not said, and stops at delivery with the proof.

## Measured

- 32 min 4K video to 3 reels with no one watching: about 17 min on an M4.
- `finalizar` (render + frame-by-frame check): 2 to 2.7× the reel length.
- Agent changes are tested with an A/B harness (`avaliacao/`): the current agent against a candidate on fixed cases, scored automatically and by a judge model. One round rejected a candidate that scored lower than the control.

## Usage

```bash
./instalar.sh                                   # installs the agent and the `amarelo` command (this machine)
amarelo diagnostico --teste                     # edits a 7 s test video end to end
amarelo diagnostico --teste --estilo laranja
```

Then, in Claude Code: `edita esse vídeo no estilo amarelo: <path>`. The full flow and file formats are in `MANUAL.md`.

`pacote/empacotar.py` builds a zip for other machines (macOS and Windows) and refuses to build if it finds local paths, client names or API keys in any file.

```bash
python3 -m unittest discover -p 'test_*.py'                    # editor (needs hypothesis)
python3 -m unittest discover -s verificar-final -p 'test_*.py'  # final verifier (needs numpy and ffmpeg)
```

## License

MIT for the code. Fonts (SIL OFL 1.1) and the YuNet model (MIT) keep their own licenses: see `pacote/LICENCAS.md`.
