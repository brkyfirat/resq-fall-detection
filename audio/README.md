# Audio prompts (DFPlayer Mini)

| File | Text (Turkish) | English meaning | When it plays |
|---|---|---|---|
| `0001.mp3` | Sistem aktif. | System active. | On boot |
| `0002.mp3` | Düşme algılandı. İyiyseniz C tuşuna, yardım gerekiyorsa B tuşuna basın. | Fall detected. Press C if you are OK, B if you need help. | Fall detected by the camera AI |
| `0003.mp3` | Yardım çağrılıyor. | Calling for help. | B pressed, or no answer before timeout |
| `0004.mp3` | İyi olduğunuz kaydedildi, alarm iptal. | Marked as OK, alarm cancelled. | C pressed |

## microSD card setup
1. Format a microSD card (≤ 32 GB) as **FAT32**.
2. Copy the `sd_card/mp3` folder to the card root, so the card has `/mp3/0001.mp3` and so on.
3. On macOS, run `dot_clean /Volumes/<CARD>` afterwards to remove hidden `._` files.
4. In firmware, `playMp3Folder(n)` plays `/mp3/000n.mp3` by name.

## Regenerating the audio
```
pip install edge-tts
python tts/generate_audio.py
```
Voice: `tr-TR-EmelNeural` (Microsoft Edge neural TTS). Edit `PROMPTS` in the script to change the texts.
