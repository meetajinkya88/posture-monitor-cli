import math
from collections import deque
from dataclasses import dataclass, field
import cv2
import mediapipe as mp


@dataclass
class Result:
    detected: bool
    posture: str
    neck_angle: float
    torso_angle: float
    forward_lean_angle: float
    reason: str
    # Which parts were actually measured (visibility was sufficient)
    neck_measured: bool = False
    torso_measured: bool = False
    forward_lean_measured: bool = False


class PostureDetector:
    SMOOTH_WINDOW = 5  # frames to average for smoothing noisy readings
    MIN_LANDMARK_VISIBILITY = 0.5  # per-landmark visibility threshold

    def __init__(self, min_detection_confidence=0.5, model_complexity=1,
                 neck_threshold=35.0, torso_threshold=15.0,
                 forward_lean_threshold=30.0, min_visibility_sum=1.5):
        self.mp_pose = mp.solutions.pose
        self.pose = self.mp_pose.Pose(
            static_image_mode=True,
            model_complexity=model_complexity,
            enable_segmentation=False,
            min_detection_confidence=min_detection_confidence,
        )
        self.neck_threshold = neck_threshold
        self.torso_threshold = torso_threshold
        self.forward_lean_threshold = forward_lean_threshold
        self.min_visibility_sum = min_visibility_sum
        # Smoothing buffers for noisy z-based readings
        self._neck_buf = deque(maxlen=self.SMOOTH_WINDOW)
        self._torso_buf = deque(maxlen=self.SMOOTH_WINDOW)
        self._fwd_lean_buf = deque(maxlen=self.SMOOTH_WINDOW)

    @staticmethod
    def angle_from_vertical(p1, p2):
        dx = p2[0] - p1[0]
        dy = abs(p2[1] - p1[1]) + 1e-6
        return abs(math.degrees(math.atan(dx / dy)))

    @staticmethod
    def forward_lean_from_depth(ear_y, ear_z, shoulder_y, shoulder_z):
        """Sagittal-plane angle using depth (z) and vertical (y) from MediaPipe.

        Larger angle = more forward lean (ear closer to camera than shoulder).
        Uses normalized MediaPipe coordinates (.y and .z) directly.
        """
        dz = abs(shoulder_z - ear_z)
        dy = abs(ear_y - shoulder_y) + 1e-6
        return abs(math.degrees(math.atan2(dz, dy)))

    def _smoothed(self, buf, new_value):
        """Add a value to the buffer and return the smoothed (average) value."""
        buf.append(new_value)
        return sum(buf) / len(buf)

    def _pick_side(self, lm):
        """Pick the side (left or right) with better overall visibility."""
        left = (
            lm[self.mp_pose.PoseLandmark.LEFT_EAR],
            lm[self.mp_pose.PoseLandmark.LEFT_SHOULDER],
            lm[self.mp_pose.PoseLandmark.LEFT_HIP],
        )
        right = (
            lm[self.mp_pose.PoseLandmark.RIGHT_EAR],
            lm[self.mp_pose.PoseLandmark.RIGHT_SHOULDER],
            lm[self.mp_pose.PoseLandmark.RIGHT_HIP],
        )
        left_vis = sum(l.visibility for l in left)
        right_vis = sum(r.visibility for r in right)
        return left if left_vis >= right_vis else right

    def analyze(self, frame):
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        result = self.pose.process(rgb)
        if not result.pose_landmarks:
            return Result(False, "unknown", 0.0, 0.0, 0.0, "No person detected")

        h, w, _ = frame.shape
        lm = result.pose_landmarks.landmark
        ear_lm, shoulder_lm, hip_lm = self._pick_side(lm)

        # Determine which landmark pairs have sufficient visibility
        ear_vis = ear_lm.visibility >= self.MIN_LANDMARK_VISIBILITY
        shoulder_vis = shoulder_lm.visibility >= self.MIN_LANDMARK_VISIBILITY
        hip_vis = hip_lm.visibility >= self.MIN_LANDMARK_VISIBILITY

        can_measure_neck = ear_vis and shoulder_vis
        can_measure_torso = shoulder_vis and hip_vis
        can_measure_fwd_lean = ear_vis and shoulder_vis

        if not can_measure_neck and not can_measure_torso:
            vis_info = f"ear={ear_lm.visibility:.2f} shoulder={shoulder_lm.visibility:.2f} hip={hip_lm.visibility:.2f}"
            return Result(False, "unknown", 0.0, 0.0, 0.0,
                          f"Insufficient landmark visibility ({vis_info})")

        # Compute angles only for visible parts
        neck_angle = 0.0
        torso_angle = 0.0
        forward_lean = 0.0

        if can_measure_neck:
            ear = (ear_lm.x * w, ear_lm.y * h)
            shoulder = (shoulder_lm.x * w, shoulder_lm.y * h)
            raw_neck = self.angle_from_vertical(shoulder, ear)
            neck_angle = self._smoothed(self._neck_buf, raw_neck)

        if can_measure_torso:
            shoulder_px = (shoulder_lm.x * w, shoulder_lm.y * h)
            hip = (hip_lm.x * w, hip_lm.y * h)
            raw_torso = self.angle_from_vertical(hip, shoulder_px)
            torso_angle = self._smoothed(self._torso_buf, raw_torso)

        if can_measure_fwd_lean:
            raw_fwd = self.forward_lean_from_depth(
                ear_lm.y, ear_lm.z, shoulder_lm.y, shoulder_lm.z
            )
            forward_lean = self._smoothed(self._fwd_lean_buf, raw_fwd)

        # Determine bad posture only from parts that are actually measurable
        bad_parts = []
        if can_measure_neck and neck_angle > self.neck_threshold:
            bad_parts.append(f"neck {neck_angle:.1f}>{self.neck_threshold:.1f}")
        if can_measure_torso and torso_angle > self.torso_threshold:
            bad_parts.append(f"torso {torso_angle:.1f}>{self.torso_threshold:.1f}")
        if can_measure_fwd_lean and forward_lean > self.forward_lean_threshold:
            bad_parts.append(f"fwd_lean {forward_lean:.1f}>{self.forward_lean_threshold:.1f}")

        posture = "bad" if bad_parts else "good"

        # Build reason with angle vs threshold comparison
        parts = []
        if can_measure_neck:
            parts.append(f"neck={neck_angle:.1f}/{self.neck_threshold:.1f}")
        if can_measure_torso:
            parts.append(f"torso={torso_angle:.1f}/{self.torso_threshold:.1f}")
        if can_measure_fwd_lean:
            parts.append(f"fwd_lean={forward_lean:.1f}/{self.forward_lean_threshold:.1f}")
        vis_info = f"ear={ear_lm.visibility:.2f} shldr={shoulder_lm.visibility:.2f} hip={hip_lm.visibility:.2f}"
        parts.append(f"vis({vis_info})")
        if bad_parts:
            parts.append(f"BAD:[{', '.join(bad_parts)}]")
        reason = " ".join(parts)

        return Result(
            detected=True,
            posture=posture,
            neck_angle=neck_angle,
            torso_angle=torso_angle,
            forward_lean_angle=forward_lean,
            reason=reason,
            neck_measured=can_measure_neck,
            torso_measured=can_measure_torso,
            forward_lean_measured=can_measure_fwd_lean,
        )

    def close(self):
        self.pose.close()
