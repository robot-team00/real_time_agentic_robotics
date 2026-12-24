"""Write the state of a real-time agent episode into its recorded video.

    python tools/label_rt_video.py <transcript.json> <recorded.mp4> <labelled.mp4> [title]

The recording (L4_INSPECT_REALTIME_VIDEO=1) holds, for every turn of the
transcript, one frame for the observation, one for every control step the robot
waited, and one for every control step it moved. Each frame gets: whether the
robot waits for the model or moves, whether a model call is in flight while it
moves (look marks, planning ahead), the clock, the running totals and the note
of the motion being played.
"""

from __future__ import annotations

import json
import sys

import cv2
import imageio.v2 as iio


def main() -> None:
    transcript, source, target = sys.argv[1:4]
    title = sys.argv[4] if len(sys.argv) > 4 else ""
    turns = json.load(open(transcript))["turns"]
    # A reply asked for while the robot moved is recorded in the turn that asked
    # and used in a later one.
    used_at: dict[int, list[dict]] = {}
    flights: list[tuple[int, int]] = []
    for turn in turns:
        for call in turn["llm_calls"]:
            kind = "look" if "look" in call else "ahead" if "ahead" in call else None
            if kind is None:
                continue
            if call[kind] == "used":
                used_at.setdefault(call["policy_step_used"], []).append(call)
                flights.append((turn["policy_step"], call["policy_step_used"]))
    labels = []
    calls = 0
    note = ""
    for turn in turns:
        step = turn["policy_step"]
        calls += len(turn["llm_calls"])
        for call in [*used_at.get(step, []), *turn["llm_calls"]]:
            prepared = "look" in call or "ahead" in call
            if prepared and call not in used_at.get(step, []):
                continue
            arguments = call.get("arguments") or {}
            if call.get("accepted") and call.get("tool") in ("move_eef", "repeat", "proceed"):
                text = str(arguments.get("note") or "")
                note = f"{call['tool']}: {text}" if text else str(call["tool"])
        flying = any(start <= step < end for start, end in flights)
        waited = int(turn["timing"].get("wait_steps", 0))
        moved = int(turn["execution"]["executed_waypoints"])
        labels.append(("obs", calls, note, flying))
        labels += [("wait", calls, note, False)] * waited
        labels += [("move", calls, note, flying)] * moved
    reader = iio.get_reader(source)
    writer = iio.get_writer(target, fps=25, macro_block_size=None, quality=6)
    clock = waited = moved = hidden = 0
    for index, frame in enumerate(reader):
        state, calls, note, flying = labels[index] if index < len(labels) else ("move", calls, "", False)
        if state == "wait":
            waited += 1
        elif state == "move":
            moved += 1
            hidden += flying
        if state != "obs":
            clock += 1
        height, width = frame.shape[:2]
        frame = frame.copy()
        cv2.rectangle(frame, (0, 0), (width, 50), (0, 0, 0), -1)
        if state != "move":
            text, colour = "WAITING FOR THE MODEL", (255, 80, 80)
        elif flying:
            text, colour = "ROBOT MOVING + MODEL INFERENCE", (80, 200, 255)
        else:
            text, colour = "ROBOT MOVING", (80, 255, 80)
        cv2.putText(frame, text, (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.6, colour, 2, cv2.LINE_AA)
        cv2.putText(frame, f"t = {clock / 25:5.1f} s", (width - 120, 20),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1, cv2.LINE_AA)
        cv2.putText(
            frame,
            f"{title}  calls {calls}  waited {waited / 25:.1f} s  moved {moved / 25:.1f} s",
            (8, 42), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (220, 220, 220), 1, cv2.LINE_AA,
        )
        if state == "move" and note:
            cv2.rectangle(frame, (0, height - 22), (width, height), (0, 0, 0), -1)
            cv2.putText(frame, note[:92], (6, height - 7), cv2.FONT_HERSHEY_SIMPLEX, 0.38,
                        (255, 255, 255), 1, cv2.LINE_AA)
        writer.append_data(frame)
    writer.close()
    print(
        f"frames {index + 1} labels {len(labels)} clock {clock / 25:.1f} s "
        f"waited {waited / 25:.1f} s moved {moved / 25:.1f} s "
        f"(of which a model call was in flight {hidden / 25:.1f} s)"
    )


if __name__ == "__main__":
    main()
