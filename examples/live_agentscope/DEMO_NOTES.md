# AgentScope live demos

真实调用 AgentScope 网关生成；**没有调用上传接口**。

| Demo | Model | 规格 | 文件 | QC |
|---|---|---|---|---|
| qwen_concept_cover | qwen-image-3.0 | 1920*1080 | `qwen_concept_cover.png` | ✅ |
| qwen_lab_cover | qwen-image-3.0 | 1920*1080 | `qwen_lab_cover.png` | ✅ |
| qwen_social_bg | qwen-image-3.0 | 1080*1920 | `qwen_social_bg.png` | ✅ |
| wan3_neural_t2v | wan3.0-video-prime | 5s 16:9 480P | `wan3_neural_t2v.mp4` | ✅ |
| wan3_lab_i2v | wan3.0-video-prime | 5s 16:9 480P | `wan3_lab_i2v.mp4` | ✅ |
| wan3_social_t2v | wan3.0-video-prime | 5s 9:16 480P | `wan3_social_t2v.mp4` | ✅ |

## Prompts

### qwen_concept_cover

```text
Abstract conceptual cover for a scientific workshop on machine learning for molecular discovery, luminous blue and teal particles forming an elegant neural-network-like flow, dark navy background, premium editorial design, no text, no letters, no logos, no charts, no fake data, decorative conceptual only
```

- seed: `20261216`
- reference: `none`
- source URL (redacted): `https://dashscope-463f.oss-accelerate.aliyuncs.com/1d/67/20261216/03525a40/9cd30862-ac26-957d-8df4-59a97089c77a_qwen_image3_serving_output_0.png`

### qwen_lab_cover

```text
Cinematic wide shot of an empty modern research laboratory at dawn, glass benches and microscopes, cool blue morning light with subtle teal highlights, shallow depth of field, premium editorial photography, no people, no text, no logos, no charts, no fake data
```

- seed: `20261217`
- reference: `none`
- source URL (redacted): `https://dashscope-463f.oss-accelerate.aliyuncs.com/1d/69/20261216/03525a40/ca1f0516-cfc3-9a3f-8980-26395de9435b_qwen_image3_serving_output_0.png`

### qwen_social_bg

```text
Vertical abstract science background for a research short video, dark navy space with flowing blue and teal particle waves and a small warm orange accent, elegant depth, clean center area for later captions, no text, no letters, no logos, no charts, no fake data, decorative conceptual only
```

- seed: `20261218`
- reference: `none`
- source URL (redacted): `https://dashscope-463f.oss-accelerate.aliyuncs.com/1d/85/20261216/03525a40/cbf234d9-e695-9500-b96c-bfad3f927938_qwen_image3_serving_output_0.png`

### wan3_neural_t2v

```text
Slow cinematic push through a luminous abstract neural network made of blue and teal particles, connections gently pulsing, dark navy depth, elegant scientific atmosphere, no text, no logos, no charts, no fake data, decorative conceptual only
```

- seed: `20261216`
- reference: `none`
- source URL (redacted): `https://dashscope-463f.oss-accelerate.aliyuncs.com/1d/49/20261216/086a3335/b8e95cb01b5b4fe58ec878248ef722d9-metadata_Vs1PXEVz_271b69e7e501.mp4`

### wan3_lab_i2v

```text
Use Image 1 as the exact starting frame. The camera slowly dollies forward between the laboratory benches, microscope glass catches a soft morning highlight, subtle depth parallax, stable architecture, no people, no text, no logos, no charts, no fake data. End on a calm wide view of the same laboratory.
```

- seed: `20261217`
- reference: `qwen_lab_cover`
- source URL (redacted): `https://dashscope-463f.oss-accelerate.aliyuncs.com/1d/92/20261216/086a3335/01cd9fc0dcc349f780258734e7b6069a-metadata_3g34CrTp_6496438c5b43.mp4`

### wan3_social_t2v

```text
Vertical slow upward move through flowing blue and teal particle waves in dark navy space, a small warm orange light drifting in the lower third, clean center for later captions, elegant scientific mood, no text, no logos, no charts, no fake data, decorative conceptual only
```

- seed: `20261218`
- reference: `none`
- source URL (redacted): `https://dashscope-463f.oss-accelerate.aliyuncs.com/1d/ba/20261216/086a3335/6434d3a05d2842d686e677330a6761bf-metadata_Q3rl9IV8_db7ec069319e.mp4`

## AI disclosure

All images and clips are decorative/conceptual scientific visuals. They contain no real experimental data, no citations and no fabricated charts. Do not present them as empirical evidence.
