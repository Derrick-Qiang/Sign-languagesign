import * as THREE from "/animation/vendor/three.module.js";
import { stabilizeQuaternionTrack } from "./stabilization.js";
import { COURSE_LEFT_REST_JOINTS, createBodyClearance, selectContactTrack } from "./body-clearance.js";
import { forwardKinematics, solveTwoBone, selectSourcePoses, SOURCE_TEMPORAL_PROFILE, GESTURE_REFINEMENT_PROFILE } from "./motion-geometry.mjs";
export function axisAngleQuaternion(vector) {
  if (vector?.length !== 3 || !vector.every(Number.isFinite))
    throw new Error("demoInvalidRotation");
  const v = new THREE.Vector3(...vector),
    angle = v.length();
  return angle < 1e-9
    ? new THREE.Quaternion()
    : new THREE.Quaternion().setFromAxisAngle(v.divideScalar(angle), angle);
}
export function sourceWorldRotations(pose, parents) {
  const world = [];
  pose.forEach((v, i) => {
    const q = axisAngleQuaternion(v);
    if (i > 0) q.premultiply(world[parents[i]]);
    world.push(q);
  });
  return world;
}
export function boneFrame(direction, normal) {
  if (
    !direction.toArray().every(Number.isFinite) ||
    direction.lengthSq() < 1e-12 ||
    !normal.toArray().every(Number.isFinite)
  )
    throw new Error("demoInvalidRotation");
  const y = direction.clone().normalize(),
    z = normal.clone().addScaledVector(y, -normal.dot(y));
  if (z.lengthSq() < 1e-8) z.set(0, 1, 0).addScaledVector(y, -y.y);
  if (z.lengthSq() < 1e-8) z.set(1, 0, 0).addScaledVector(y, -y.x);
  z.normalize();
  const x = new THREE.Vector3().crossVectors(y, z).normalize();
  z.crossVectors(x, y);
  return new THREE.Quaternion().setFromRotationMatrix(
    new THREE.Matrix4().makeBasis(x, y, z),
  );
}
const links = [
  ["neck", 12, 15],
  ["head", 15, null],
  ["leftShoulder", 13, 16],
  ["rightShoulder", 14, 17],
  ["leftUpperArm", 16, 18],
  ["rightUpperArm", 17, 19],
  ["leftLowerArm", 18, 20],
  ["rightLowerArm", 19, 21],
  ["leftHand", 20, 28],
  ["rightHand", 21, 43],
];
for (const [side, starts] of [
  ["left", [37, 25, 28, 34, 31]],
  ["right", [52, 40, 43, 49, 46]],
]) {
  for (const [i, finger] of [
    "Thumb",
    "Index",
    "Middle",
    "Ring",
    "Little",
  ].entries()) {
    const names =
      i === 0
        ? ["Metacarpal", "Proximal", "Distal"]
        : ["Proximal", "Intermediate", "Distal"];
    for (let j = 0; j < 3; j++)
      links.push([
        side + finger + names[j],
        starts[i] + j,
        j < 2 ? starts[i] + j + 1 : null,
      ]);
  }
}
export function createT08Retarget(rig, modelRoot, bundle, { wristAnchor } = {}) {
  const playingPose = rig.capture();
  let binding, sourceBasis, targetBasis, armSettings, sourceCenter, targetCenter;
  let diagnostics = null;
  let clearance = null;
  let previousClearanceOffsets;
  let previousClearanceRotations;
  let previousLeftRestTwist;
  const position = name => rig.bones[name].getWorldPosition(new THREE.Vector3());
  function basis(left, right, up) {
    const x = left.clone().sub(right).normalize();
    const y = up.clone().addScaledVector(x, -up.dot(x)).normalize();
    const z = new THREE.Vector3().crossVectors(x, y).normalize();
    return new THREE.Matrix3().set(x.x,y.x,z.x, x.y,y.y,z.y, x.z,y.z,z.z);
  }
  try {
    rig.reset();
    modelRoot.updateMatrixWorld(true);
    const rest = bundle.restJoints.map((v) => new THREE.Vector3(...v));
    sourceBasis = basis(rest[16], rest[17], rest[12].clone().sub(rest[0])).transpose();
    targetBasis = basis(position("leftUpperArm"), position("rightUpperArm"), position("neck").sub(position("hips")));
    armSettings = [["left",16,18,20], ["right",17,19,21]].map(([side,upper,lower,hand]) => ({
      side, upper, lower, hand,
      scale: (position(side+"UpperArm").distanceTo(position(side+"LowerArm")) +
        position(side+"LowerArm").distanceTo(position(side+"Hand"))) /
        (rest[upper].distanceTo(rest[lower]) + rest[lower].distanceTo(rest[hand])),
    }));
    sourceCenter = rest[16].clone().add(rest[17]).multiplyScalar(0.5);
    targetCenter = position("leftUpperArm").add(position("rightUpperArm")).multiplyScalar(0.5);
    const palmNormals = {};
    for (const [side, w, index, little] of [
      ["left", 20, 25, 31],
      ["right", 21, 40, 46],
    ])
      palmNormals[side] = new THREE.Vector3()
        .crossVectors(
          rest[index].clone().sub(rest[w]),
          rest[little].clone().sub(rest[w]),
        )
        .normalize();
    const targetPalm = {};
    for (const side of ["left", "right"]) {
      const w = rig.bones[side + "Hand"].getWorldPosition(new THREE.Vector3());
      const index = rig.bones[side + "IndexProximal"]
        .getWorldPosition(new THREE.Vector3())
        .sub(w);
      const little = rig.bones[side + "LittleProximal"]
        .getWorldPosition(new THREE.Vector3())
        .sub(w);
      targetPalm[side] = new THREE.Vector3()
        .crossVectors(index, little)
        .normalize();
    }
    binding = links.map(([name, joint, next]) => {
      const bone = rig.bones[name];
      if (!bone) throw new Error("demoMissingBone");
      const restWorld = bone.getWorldQuaternion(new THREE.Quaternion());
      const restPosition = bone.getWorldPosition(new THREE.Vector3());
      const sourceDir =
        next !== null
          ? rest[next].clone().sub(rest[joint])
          : rest[joint].clone().sub(rest[bundle.parents[joint]]);
      let targetChild;
      if (name.endsWith("UpperArm"))
        targetChild = rig.bones[name.replace("UpperArm", "LowerArm")];
      else if (name.endsWith("LowerArm"))
        targetChild = rig.bones[name.replace("LowerArm", "Hand")];
      else if (name.endsWith("Shoulder"))
        targetChild = rig.bones[name.replace("Shoulder", "UpperArm")];
      else if (name.endsWith("Hand"))
        targetChild = rig.bones[name.replace("Hand", "MiddleProximal")];
      else if (name === "neck") targetChild = rig.bones.head;
      else if (next !== null) targetChild = bone.children.find((c) => c.isBone);
      const targetDir = targetChild
        ? targetChild.getWorldPosition(new THREE.Vector3()).sub(restPosition)
        : restPosition
            .clone()
            .sub(bone.parent.getWorldPosition(new THREE.Vector3()));
      const side = name.startsWith("left")
        ? "left"
        : name.startsWith("right")
          ? "right"
          : null;
      const isFinger = joint >= 25 || name.endsWith("Hand");
      const sourceNormal = isFinger
        ? palmNormals[side]
        : new THREE.Vector3(0, 0, 1);
      const targetNormal = isFinger
        ? targetPalm[side]
        : new THREE.Vector3(0, 0, 1);
      const correction = boneFrame(sourceDir, sourceNormal).multiply(
        boneFrame(targetDir, targetNormal).invert(),
      );
      // Neck/head are already upright in both skeletons; face/hair child offsets
      // are not segment directions and must not rotate the avatar's head at REST.
      const alignedRest =
        name === "neck" || name === "head"
          ? restWorld
          : correction.multiply(restWorld);
      if (rig.profile.corrections?.[name]) alignedRest.multiply(axisAngleQuaternion(rig.profile.corrections[name]));
      return { name, bone, joint, alignedRest };
    });
  } finally {
    rig.interpolate(playingPose, playingPose, 1);
    modelRoot.updateMatrixWorld(true);
  }
  function poseTargets(pose) {
    rig.reset();
    modelRoot.updateMatrixWorld(true);
    const world = [];
    pose.forEach((v, i) => {
      const q = axisAngleQuaternion(v);
      if (i > 0) q.premultiply(world[bundle.parents[i]]);
      world.push(q);
    });
    const targets = {};
    for (const b of binding) {
      const desired = world[b.joint].clone().multiply(b.alignedRest);
      const parentWorld = b.bone.parent.getWorldQuaternion(
        new THREE.Quaternion(),
      );
      b.bone.quaternion.copy(parentWorld.invert().multiply(desired));
      b.bone.updateWorldMatrix(false, true);
      targets[b.name] = b.bone.quaternion.clone();
    }
    // Jaw values belong to SMPL-X, whose axes differ; hold avatar face at rest for this prototype.
    rig.reset();
    modelRoot.updateMatrixWorld(true);
    return targets;
  }
  function setWorldRotation(bone, world) {
    const parent = bone.parent.getWorldQuaternion(new THREE.Quaternion());
    bone.quaternion.copy(parent.invert().multiply(world));
    bone.updateWorldMatrix(false, true);
  }
  function pointBone(bone, child, target) {
    const origin = bone.getWorldPosition(new THREE.Vector3());
    const from = child.getWorldPosition(new THREE.Vector3()).sub(origin).normalize();
    const to = target.clone().sub(origin).normalize();
    const delta = new THREE.Quaternion().setFromUnitVectors(from, to);
    setWorldRotation(bone, delta.multiply(bone.getWorldQuaternion(new THREE.Quaternion())));
  }
  function limitWristBend(orientation, arm, bend) {
    if (!bend) return orientation;
    const palm = rig.bones[arm.side+"MiddleProximal"].position.clone().applyQuaternion(orientation).normalize();
    const forearm = position(arm.side+"Hand").sub(position(arm.side+"LowerArm")).normalize();
    const angle = palm.angleTo(forearm);
    if (angle <= bend.start) return orientation;

    const range = bend.limit - bend.start;
    const limited = bend.start - range * Math.expm1((bend.start - angle) / range);
    const straighten = new THREE.Quaternion().setFromUnitVectors(palm, forearm);
    const correction = new THREE.Quaternion().slerp(straighten, bend.blend * (angle - limited) / angle);
    return orientation.clone().premultiply(correction);
  }
  function distributeWristTwist(arm, share, visibilityRest) {
    const handName = arm.side+"Hand";
    const hand = rig.bones[handName];
    const forearm = rig.bones[arm.side+"LowerArm"];
    const axis = position(handName).sub(position(arm.side+"LowerArm")).normalize();
    const handWorld = hand.getWorldQuaternion(new THREE.Quaternion());
    const reference = hand.parent.getWorldQuaternion(new THREE.Quaternion()).multiply(rig.rest[handName].quaternion);
    const relative = handWorld.clone().multiply(reference.invert());
    const axial = axis.dot(new THREE.Vector3(relative.x, relative.y, relative.z));
    let correction;
    if (visibilityRest) {
      // A half turn has two equivalent quaternion signs. Keep an in-progress
      // relaxation on the same roll branch so its forearm cannot snap over.
      const turn = 2 * Math.PI;
      let angle = Math.hypot(axial, relative.w) < 1e-8 ? previousLeftRestTwist ?? 0 : 2 * Math.atan2(axial, relative.w);
      angle -= turn * Math.round((angle - (previousLeftRestTwist ?? 0)) / turn);
      previousLeftRestTwist = THREE.MathUtils.clamp(angle, -Math.PI, Math.PI);
      correction = new THREE.Quaternion().setFromAxisAngle(axis, previousLeftRestTwist * share);
    } else {
      const twist = new THREE.Quaternion(axis.x * axial, axis.y * axial, axis.z * axial, relative.w).normalize();
      correction = new THREE.Quaternion().slerp(twist, share);
    }
    // Spread the roll along the forearm without changing the palm orientation
    // or the two arm endpoints. The wrist seam no longer absorbs the full roll.
    setWorldRotation(forearm, forearm.getWorldQuaternion(new THREE.Quaternion()).premultiply(correction));
    setWorldRotation(hand, handWorld);
  }
  function constrain(frame, pose, guard, preferred, contact) {
    rig.interpolate(frame, frame, 1); modelRoot.updateMatrixWorld(true);
    const source = forwardKinematics(pose, bundle.parents, bundle.restJoints).positions;
    for (const arm of armSettings) {
      const upper = rig.bones[arm.side+"UpperArm"], lower = rig.bones[arm.side+"LowerArm"], hand = rig.bones[arm.side+"Hand"];
      const root = position(arm.side+"UpperArm");
      const offset = new THREE.Vector3(...source[arm.hand]).sub(new THREE.Vector3(...source[arm.upper]));
      const goal = wristAnchor === "centre"
        ? new THREE.Vector3(...source[arm.hand]).sub(sourceCenter).applyMatrix3(sourceBasis).applyMatrix3(targetBasis).multiplyScalar((armSettings[0].scale + armSettings[1].scale) / 2).add(targetCenter)
        : offset.applyMatrix3(sourceBasis).applyMatrix3(targetBasis).multiplyScalar(arm.scale).add(root);
      const before = position(arm.side+"Hand").distanceTo(goal);
      const orientation = hand.getWorldQuaternion(new THREE.Quaternion());
      const solved = solveTwoBone(root.toArray(), position(arm.side+"LowerArm").toArray(), position(arm.side+"Hand").toArray(), goal.toArray());
      pointBone(upper, lower, new THREE.Vector3(...solved.elbow));
      pointBone(lower, hand, new THREE.Vector3(...solved.wrist));
      const calibration = contact?.[arm.side];
      const rotation=calibration?.rotation || [0,0,0];
      const delta=axisAngleQuaternion(rotation);
      orientation.premultiply(delta);
      setWorldRotation(hand, limitWristBend(orientation, arm, calibration?.bend));
      if(guard?.available){
        const hint=calibration?.offset;
        const start=position(arm.side+"Hand"),offset=guard.offset(arm.side,.06,hint?new THREE.Vector3(...hint):preferred?.[arm.side]);
        if(offset.lengthSq()>1e-12){
          const safe=solveTwoBone(root.toArray(),position(arm.side+"LowerArm").toArray(),start.toArray(),start.clone().add(offset).toArray());
          pointBone(upper,lower,new THREE.Vector3(...safe.elbow));
          pointBone(lower,hand,new THREE.Vector3(...safe.wrist));
          setWorldRotation(hand, limitWristBend(orientation, arm, calibration?.bend));
          diagnostics.body_clearance.adjusted_hands++;
          diagnostics.body_clearance.max_offset=Math.max(diagnostics.body_clearance.max_offset,start.distanceTo(position(arm.side+"Hand")));
        }
        const actualOffset=position(arm.side+"Hand").sub(start);
        const previous=previousClearanceOffsets[arm.side];
        if(previous)diagnostics.body_clearance.max_offset_step=Math.max(diagnostics.body_clearance.max_offset_step,actualOffset.distanceTo(previous));
        previousClearanceOffsets[arm.side]=actualOffset;
        const angle=Math.hypot(...rotation),previousRotation=previousClearanceRotations[arm.side];
        diagnostics.body_clearance.max_wrist_rotation=Math.max(diagnostics.body_clearance.max_wrist_rotation,angle);
        if(previousRotation)diagnostics.body_clearance.max_wrist_rotation_step=Math.max(diagnostics.body_clearance.max_wrist_rotation_step,delta.angleTo(previousRotation));
        previousClearanceRotations[arm.side]=delta;
        diagnostics.body_clearance.remaining_core_hits+=guard.coreHits(arm.side);
      }
      if (calibration?.forearmTwistShare) distributeWristTwist(arm, calibration.forearmTwistShare, calibration.visibilityRest);
      diagnostics.samples++;
      diagnostics.before_sum += before;
      diagnostics.after_sum += position(arm.side+"Hand").distanceTo(goal);
      diagnostics.clamped += Number(solved.clamped);
    }
    return Object.fromEntries(binding.map(b => [b.name, b.bone.quaternion.clone()]));
  }
  function compile(
    clip,
    {
      stabilize = clip.experimental === true,
      stabilizationProfile = clip.gesture_refinement?.profile || clip.display_stabilization_profile,
      positionConstraints = false,
      bodyClearance = false,
    } = {},
  ) {
    const snapshot = rig.capture();
    try {
      if(bodyClearance&&!clearance){rig.reset();modelRoot.updateMatrixWorld(true);clearance=createBodyClearance(rig,modelRoot);}
      const sourceSpace = stabilize && [SOURCE_TEMPORAL_PROFILE,GESTURE_REFINEMENT_PROFILE].includes(stabilizationProfile);
      const guard=bodyClearance?clearance:null;
      const contactTrack=positionConstraints&&guard?.available&&stabilize
        ?selectContactTrack(clip,bundle.sha256,stabilizationProfile,rig.avatarSha256,bundle.display_repair):null;
      const poses = selectSourcePoses(clip,{stabilize,profile:stabilizationProfile});
      const raw = poses.map((p) => poseTargets(p));
      let frames = stabilize && !sourceSpace
        ? stabilizeQuaternionTrack(raw, clip.fps, stabilizationProfile)
        : raw;
      // Independent finger filtering changes handshape and can destroy contacts.
      // Display repair owns arm/wrist placement; retain the original source's
      // thirty local finger rotations on this avatar, including source-space
      // repair profiles whose body rotations use a derived pose stream.
      if (stabilize) {
        const handSource = sourceSpace ? clip.poses.map(poseTargets) : raw;
        frames = frames.map((frame, i) => {
          const result = { ...frame };
          for (const name of Object.keys(frame)) {
            if (/Thumb|Index|Middle|Ring|Little/.test(name)) result[name] = handSource[i][name].clone();
          }
          return result;
        });
      }
      const correctedFingers = contactTrack?.frames.some(frame => frame?.fingers);
      if (correctedFingers) {
        frames = frames.map((frame, i) => {
          const fingers = contactTrack.frames[i]?.fingers;
          if (!fingers) return frame;
          const result = { ...frame };
          for (const [name, correction] of Object.entries(fingers)) {
            result[name] = frame[name].clone().premultiply(axisAngleQuaternion(correction));
          }
          return result;
        });
      }
      const beginDiagnostics=()=>({strategy:"source-wrist-ik-v1",...(wristAnchor==="centre"?{wrist_anchor:"centre"}:{}),
        handshape_source:contactTrack?.left_rest?"source-with-visibility-rest":correctedFingers?"original-poses-with-contact-calibration":"original-poses",
        samples:0,before_sum:0,after_sum:0,clamped:0});
      diagnostics=beginDiagnostics();
      let preferred;
      if(positionConstraints&&guard?.available){
        const trial=frames.map((frame,i)=>constrain(frame,poses[i],null,null,contactTrack?.frames[i]));
        const required=trial.map(frame=>{
          rig.interpolate(frame,frame,1);modelRoot.updateMatrixWorld(true);
          return {left:guard.offset('left'),right:guard.offset('right')};
        });
        const step=.24/clip.fps,radius=Math.ceil(.06/step);
        preferred=required.map((_,i)=>{
          const result={};
          for(const side of ['left','right']){
            let magnitude=0,direction=new THREE.Vector3(),fallback=new THREE.Vector3();
            for(let j=Math.max(0,i-radius);j<=Math.min(required.length-1,i+radius);j++){
              const value=required[j][side],length=value.length(),weight=Math.max(0,length-step*Math.abs(i-j));
              if(weight>magnitude){magnitude=weight;fallback=value;}
              if(weight>0)direction.addScaledVector(value,weight/length);
            }
            result[side]=(direction.lengthSq()>1e-12?direction:fallback.clone()).normalize().multiplyScalar(magnitude);
          }
          return result;
        });
      }
      diagnostics=beginDiagnostics();
      previousClearanceOffsets={left:null,right:null};
      previousClearanceRotations={left:null,right:null};
      if(guard)diagnostics.body_clearance={profile:guard.profile,available:guard.available,contact_track:contactTrack?.id||null,adjusted_hands:0,max_offset:0,max_offset_step:0,max_wrist_rotation:0,max_wrist_rotation_step:0,remaining_core_hits:0};
      if (!positionConstraints) return frames;
      previousLeftRestTwist = null;
      return frames.map((frame, i) => {
        const rest = contactTrack?.left_rest?.[i];
        const contact = contactTrack?.frames[i];
        if (!rest) {
          previousLeftRestTwist = null;
          return constrain(frame, poses[i], guard, preferred?.[i], contact);
        }

        // Keep unreviewed poses on the ordinary stabilization path. Blend out
        // the previous left calibration while inserting the reviewed rest pose.
        const pose = poses[i].slice();
        COURSE_LEFT_REST_JOINTS.forEach((joint, j) => { pose[joint] = rest.pose[j]; });
        const display = poseTargets(pose);
        const updated = {...frame};
        for (const name of Object.keys(display)) {
          if (!name.startsWith("left") || name === "leftShoulder" ||
              (!rest.full_arm && (name === "leftUpperArm" || name === "leftLowerArm"))) continue;
          const correction = frame[name].clone().multiply(raw[i][name].clone().invert());
          updated[name] = display[name].clone().premultiply(new THREE.Quaternion().slerp(correction, 1-rest.weight));
        }
        const oldLeft = contact?.left;
        const remaining = 1-rest.weight;
        const previousShare = oldLeft?.forearmTwistShare ?? 0;
        const left = {
          ...oldLeft,
          offset: oldLeft?.offset,
          rotation: oldLeft?.rotation?.map(value => value * remaining),
          forearmTwistShare: Math.max(previousShare, previousShare * remaining + .7 * rest.weight),
          visibilityRest: true,
        };
        return constrain(updated, pose, guard, preferred?.[i], {...contact, left});
      });
    } finally {
      rig.interpolate(snapshot, snapshot, 1);
      modelRoot.updateMatrixWorld(true);
    }
  }
  return { compile, mappedBones: binding.length,
    sourcePositions(pose) {
      const scale = (armSettings[0].scale + armSettings[1].scale)/2;
      return forwardKinematics(pose,bundle.parents,bundle.restJoints).positions.map(p =>
        new THREE.Vector3(...p).sub(sourceCenter).applyMatrix3(sourceBasis).applyMatrix3(targetBasis).multiplyScalar(scale).add(targetCenter));
    },
    get diagnostics() {
    if (!diagnostics?.samples) return null;
    return { strategy: diagnostics.strategy, ...(diagnostics.wrist_anchor?{wrist_anchor:diagnostics.wrist_anchor}:{}), handshape_source: diagnostics.handshape_source, samples: diagnostics.samples, clamped: diagnostics.clamped,
      ...(diagnostics.body_clearance?{body_clearance:{...diagnostics.body_clearance}}:{}),
      wrist_error_before_mean: diagnostics.before_sum / diagnostics.samples,
      wrist_error_after_mean: diagnostics.after_sum / diagnostics.samples };
  } };
}
