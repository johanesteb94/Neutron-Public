# Voz de referencia «Lola»

`lola.wav` es la voz que la voz natural de Neutron (Qwen3-TTS) imita al narrar. Es una frase de ~11 s generada con
**Pocket TTS** de Kyutai (código MIT, pesos CC BY 4.0: <https://github.com/kyutai-labs/pocket-tts>), con su voz
integrada en español «lola», que viene de **Common Voice** de Mozilla (CC0). `lola.txt` es el texto exacto que dice.

Qwen3-TTS (Alibaba, Apache 2.0: <https://github.com/QwenLM/Qwen3-TTS>) no trae voces hispanas de fábrica: en español
se usa clonando una voz de referencia como esta. Elegida en una prueba a ciegas el 2026-12-07.

# Voz de referencia «Narrador»

`narrador.wav` es la voz que imita el narrador grave de Neutron (Qwen3-TTS). Es una frase de ~8,6 s generada con
**Kokoro-82M** (pesos Apache-2.0: <https://huggingface.co/hexgrad/Kokoro-82M>, por kokoro-onnx, MIT) con su voz
integrada `em_santa` a velocidad 0.9. Es una voz sintética: no es la voz de ninguna persona real ni se clonó a nadie.
`narrador.txt` es el texto exacto que dice. Después de Qwen3, Neutron la pasa por un tratamiento de ffmpeg (más grave,
algo más lenta, compresión y un eco corto). Elegida en la sesión del video de Navidad, 2026-12-13.
