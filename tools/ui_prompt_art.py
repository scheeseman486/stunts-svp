"""Build opaque, inverted FONTN labels with transparent sprite padding."""
import re

from project_paths import ROOT


def prompt_labels():
    return dict(re.fullmatch(r'PROMPT\((\w+), "([^"]+)"\)', line).groups()
                for line in (ROOT/'src/ui_prompt_labels.inc').read_text().splitlines())


def prompt_art(glyphs, advances, paper, ink, selected=None):
    output = {}
    for key, text in prompt_labels().items():
        if selected is not None and key not in selected:
            continue
        width = sum(advances[ord(char)] for char in text)
        padded = (width+7)//8*8
        pixels = [[paper]*width+[0]*(padded-width) for _ in range(8)]
        x = 0
        for char in text:
            for y, mask in enumerate(glyphs[ord(char)]):
                for col in range(min(8, width-x)):
                    if mask & (128>>col):
                        pixels[y][x+col] = ink
            x += advances[ord(char)]
        output[key] = bytes(pixels[y][x+col]*16+pixels[y][x+col+1]
                            for x in range(0,padded,8)
                            for y in range(8) for col in range(0,8,2))
    return output
