# Passive anti-spoofing models (app/services/face_antispoof.py)

MiniFASNetV2 (crop scale 2.7) and MiniFASNetV1SE (crop scale 4.0), 80×80 BGR input, softmax
over [spoof-print, real, spoof-screen]. From minivision-ai/Silent-Face-Anti-Spoofing
(Apache-2.0, see LICENSE): the published `.pth` weights, loaded as tensors only into a
re-implementation of the network and exported to ONNX (opset 13), with the softmax inside.
