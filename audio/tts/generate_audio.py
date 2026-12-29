"""Generate the DFPlayer voice prompts (Turkish) with Microsoft Edge neural TTS.

Usage:
    pip install edge-tts
    python generate_audio.py

Output: ../sd_card/mp3/0001.mp3 ... 0004.mp3
Copy the whole "mp3" folder to the root of a FAT32 microSD card (<= 32 GB).
In firmware, play a file with myDFPlayer.playMp3Folder(n)  ->  /mp3/000n.mp3
"""
import asyncio
import os

import edge_tts

VOICE = "tr-TR-EmelNeural"  # male alternative: "tr-TR-AhmetNeural"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "sd_card", "mp3")

PROMPTS = {
    "0001": "Sistem aktif.",
    "0002": "Düşme algılandı. İyiyseniz C tuşuna, yardım gerekiyorsa B tuşuna basın.",
    "0003": "Yardım çağrılıyor.",
    "0004": "İyi olduğunuz kaydedildi, alarm iptal.",
}


async def main() -> None:
    os.makedirs(OUT_DIR, exist_ok=True)
    for number, text in PROMPTS.items():
        path = os.path.join(OUT_DIR, f"{number}.mp3")
        await edge_tts.Communicate(text, VOICE).save(path)
        print(f"{number} ready -> {path}")


if __name__ == "__main__":
    asyncio.run(main())
