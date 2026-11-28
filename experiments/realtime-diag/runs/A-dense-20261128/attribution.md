# Failures and boundary attribution

- run: `/media/dglguser/datadisk/workspace/whh/SignLanguage-Bridge/experiments/realtime-diag/runs/A-dense-20261128`
- input: slrt-rgb320-crop270-hm170-sigma8 window16 stride1 vote1 soft_blank0.25 pose512-ref-rtmpose-detect5 geometry:center-square jpeg:90
- windows: 118; heads available: True

## Word support

### A_decode_failure
- none

### B_no_class_support
- `你` peak 0.020500 at frame 33 (rank 2, top1 0, top5 10)
- `人` peak 0.008512 at frame 64 (rank 3, top1 0, top5 9)
- `多少` peak 0.008462 at frame 88 (rank 3, top1 0, top5 3)

### uncertain_band
- `房子` peak 0.499238 at frame 59 (rank 1, top1 6, top5 40)

## Effective-region coverage

- {"windows_with_region": 118, "bodies_visible": 2333, "bodies_outside": 1160, "hands_visible": 4956, "hands_outside": 1957, "face_visible": 8024, "face_outside": 3672, "fingertips_visible": 1180, "fingertips_outside": 578, "hands_outside_fraction": 0.39487489911218726, "fingertips_outside_fraction": 0.48983050847457626, "face_outside_fraction": 0.4576271186440678, "windows_with_any_outside": 118, "mean_outside_fraction": 0.4433697913180932, "max_outside_fraction": 0.5968992248062015}

## Boundary

- {"windows_with_left_edge_repeats": 7, "max_left_edge_repeats": 7, "first_final_gloss": "这", "first_final_anchor_time": 0.03333333333333333, "first_final_left_edge_repeats": 6, "edge_padded_top1": {"0": 4, "4": 3}}

## Decoder replays

- {'stride': 1, 'vote': 1, 'soft_blank': None}: ['这', '这', '房子', '房子', '房子'] WER 1.0
- {'stride': 1, 'vote': 3, 'soft_blank': 0.25}: ['这', '房子'] WER 0.75
- {'stride': 2, 'vote': 3, 'soft_blank': 0.25}: ['房子'] WER 0.75
- {'stride': 4, 'vote': 3, 'soft_blank': 0.25}: ['房子'] WER 0.75

