import * as THREE from '/animation/vendor/three.module.js';

// Conservative mesh-derived cores detect deep overlap, not every cloth contact.
// Applied only to an explicitly enabled, verified avatar in the stage.
export function createBodyClearance(rig, root) {
  const meshes=[];
  root.updateMatrixWorld(true);
  root.traverse(node=>{if(node.isSkinnedMesh)meshes.push(node);});
  new Set(meshes.map(mesh=>mesh.skeleton)).forEach(skeleton=>skeleton.update());
  const boxes={head:new THREE.Box3(),torso:new THREE.Box3()};
  const counts={head:0,torso:0};
  const torsoBones=new Set([rig.bones.hips,rig.bones.spine,rig.bones.chest,rig.bones.upperChest]);
  const headBones=new Set();rig.bones.head?.traverse(bone=>{if(bone.isBone)headBones.add(bone);});
  for(const mesh of meshes){
    const retained=/^Object_0(?:_\d+)?$/.test(mesh.name);
    const garment=/Mandarin_jacket|Ivory_inner_panel/.test(mesh.name);
    if(!retained&&!garment)continue;
    const {skinIndex,skinWeight}=mesh.geometry.attributes;
    if(!skinIndex||!skinWeight)continue;
    const indexes=new Set(mesh.geometry.index?.array||Array.from({length:skinIndex.count},(_,i)=>i));
    for(const index of indexes){
      let head=0,torso=0;
      for(let k=0;k<4;k++){
        const weight=skinWeight.getComponent(index,k),bone=mesh.skeleton.bones[skinIndex.getComponent(index,k)];
        if(headBones.has(bone))head+=weight;
        if(torsoBones.has(bone))torso+=weight;
      }
      if(!(retained&&head>.75)&&!(garment&&torso>.75))continue;
      const point=mesh.getVertexPosition(index,new THREE.Vector3()).applyMatrix4(mesh.matrixWorld);
      if(retained&&head>.75){boxes.head.expandByPoint(point);counts.head++;}
      if(garment&&torso>.75){boxes.torso.expandByPoint(point);counts.torso++;}
    }
  }
  const colliders=[];
  for(const name of ['head','torso']){
    const anchor=rig.bones[name==='head'?'head':'upperChest'];
    const radius=boxes[name].getSize(new THREE.Vector3()).multiplyScalar(.5).multiply(new THREE.Vector3(.88,.94,.88));
    if(!anchor||counts[name]<20||radius.toArray().some(v=>!Number.isFinite(v)||v<1e-5))continue;
    colliders.push({anchor,restInverse:anchor.matrixWorld.clone().invert(),center:boxes[name].getCenter(new THREE.Vector3()),radius});
  }
  function samples(side){
    const points=[];
    for(const [name,bone] of Object.entries(rig.bones)){
      if(!name.startsWith(side)||!(/Hand$|Thumb|Index|Middle|Ring|Little/.test(name)))continue;
      const point=bone.getWorldPosition(new THREE.Vector3());points.push(point);
      if(bone.parent?.isBone&&bone!==rig.bones[side+'Hand'])points.push(point.clone().lerp(bone.parent.getWorldPosition(new THREE.Vector3()),.5));
    }
    return points;
  }
  function spaces(){return colliders.map(collider=>{
    const world=collider.anchor.matrixWorld.clone().multiply(collider.restInverse);
    return {...collider,world,undo:world.clone().invert()};
  });}
  function coreHits(side,translation=null){
    const points=samples(side);let count=0;
    for(const space of spaces())for(const point of points){
      const shifted=point.clone();if(translation)shifted.add(translation);
      if(shifted.applyMatrix4(space.undo).sub(space.center).divide(space.radius).length()<1-1e-6)count++;
    }
    return count;
  }
  function offset(side,maximum=.06,preferred=null){
    const points=samples(side),total=preferred?preferred.clone():new THREE.Vector3();
    if(total.length()>maximum)total.setLength(maximum);
    if(!points.length)return total;
    const active=spaces().map(space=>({...space,origin:new THREE.Vector3().applyMatrix4(space.undo),
      points:points.map(point=>point.clone().applyMatrix4(space.undo).sub(space.center).divide(space.radius))}));
    const localVector=(space,value)=>value.clone().applyMatrix4(space.undo).sub(space.origin).divide(space.radius);
    function score(value){
      let hits=0,depth=0;
      for(const space of active){
        const shift=localVector(space,value);
        for(const point of space.points){const radius=point.clone().add(shift).length();if(radius<1-1e-6){hits++;depth+=(1-radius)**2;}}
      }
      return {value,hits,depth,cost:value.distanceToSquared(total)+.01*value.lengthSq()};
    }
    let best=score(total);if(!best.hits)return total;
    const directions=[];
    for(let x=-1;x<=1;x++)for(let y=-1;y<=1;y++)for(let z=-1;z<=1;z++)if(x||y||z)directions.push(new THREE.Vector3(x,y,z).normalize());
    for(const space of active){
      const shift=localVector(space,total),normalMatrix=new THREE.Matrix3().getNormalMatrix(space.world);
      for(const point of space.points){
        const q=point.clone().add(shift);
        if(q.lengthSq()<1&&q.lengthSq()>1e-12)directions.push(q.divide(space.radius).applyMatrix3(normalMatrix).normalize());
      }
    }
    // Search an exit close to the anticipated offset. A single radial normal
    // can flip across the head midline and introduce a new wrist jump.
    for(const direction of directions){
      const intervals=[];
      for(const space of active){
        const shift=localVector(space,total),d=localVector(space,direction),a=d.lengthSq();
        if(a<1e-12)continue;
        for(const point of space.points){
          const q=point.clone().add(shift),b=2*q.dot(d),c=q.lengthSq()-1,discriminant=b*b-4*a*c;
          if(discriminant>0){const root=Math.sqrt(discriminant);intervals.push([(-b-root)/(2*a),(-b+root)/(2*a)]);}
        }
      }
      let distance=0;
      for(let i=0;i<=intervals.length;i++){
        let exit=distance;
        for(const [enter,end] of intervals)if(distance>enter&&distance<end)exit=Math.max(exit,end+.002);
        if(exit===distance)break;distance=exit;
      }
      const candidate=total.clone().addScaledVector(direction,distance);
      if(candidate.length()>maximum)candidate.setLength(maximum);
      const result=score(candidate);
      if(result.hits<best.hits||result.hits===best.hits&&(result.depth<best.depth-1e-12||Math.abs(result.depth-best.depth)<=1e-12&&result.cost<best.cost))best=result;
    }
    return best.value;
  }
  return {available:colliders.length>0,offset,coreHits,profile:'mesh-core-clearance-directional-v3'};
}

// A calibrated display candidate for one frozen source/configuration. This is
// not a reusable word sign and cannot inherit approval from the original clip.
const source = {
  id: 'soke-full-S000931_P0000_T00-e61082953513a62a',
  source_id: 'S000931_P0000_T00',
  parameter_sha256: '133ae12272843871572cdc449d67706c84314c595802d00ae5f658556472e5cd',
  processing_version: 'soke-full-lazy-gesture-jaw-v2',
  fps: 30,
  frames: 162,
};
const resourceSha = '1de2fba63654bdd2f0f2984d5b2c09638e8f446ff755d4c3d46b3f8b024d46cd';
const profile = 'soke-gesture-refinement-v1';
const smooth = (start, end, frame) => {
  const t = Math.max(0, Math.min(1, (frame-start)/(end-start)));
  return t*t*(3-2*t);
};

// Parent-local axis-angle vectors in degrees, calibrated against the v14A
// skins for the final part of 是. Distal and thumb joints keep the source pose.
const teacherFingerDegrees = {
  rightIndexProximal: [14.962814, .817046, -.668309],
  rightMiddleProximal: [-12.224748, -2.382655, -4.559047],
  leftIndexProximal: [7.980167, -.435750, .356443],
  leftMiddleProximal: [2.992563, -.163406, .133666],
  leftRingProximal: [-1.995042, .108937, -.089111],
  leftLittleProximal: [-7.980167, .435750, -.356443],
};

const v14aSha = '535fc9ab96ec3d837e2568817abc41d593fac1c4fcad8565b45b29c5f4472f5e';
const wordProfile = 'quaternion-temporal-adaptive-v1';
export const COURSE_LEFT_REST_JOINTS = [16, 18, 20, ...Array.from({length: 15}, (_, i) => 25 + i)];
const isRecord = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const unitInterval = value => Number.isFinite(value) && value >= 0 && value <= 1;
const boundedVector = (value, max) => Array.isArray(value) && value.length === 3 &&
  value.every(Number.isFinite) && Math.hypot(...value) <= max + 1e-8;

function validCourseArm(arm) {
  if (!isRecord(arm)) return false;
  return Object.entries(arm).every(([key, value]) => {
    if (key === 'offset') return boundedVector(value, .06);
    if (key === 'rotation') return boundedVector(value, Math.PI / 9);
    if (key === 'forearmTwistShare') return unitInterval(value);
    if (key !== 'bend' || !isRecord(value)) return false;
    const {start, limit, blend} = value;
    return Number.isFinite(start) && Number.isFinite(limit) && start >= 0 &&
      start < limit && limit <= Math.PI / 2 && unitInterval(blend);
  });
}

function validCourseFrame(frame) {
  if (frame === null) return true;
  if (!isRecord(frame)) return false;
  return Object.entries(frame).every(([key, value]) => {
    if (key === 'left' || key === 'right') return validCourseArm(value);
    if (key !== 'fingers' || !isRecord(value)) return false;
    return Object.entries(value).every(([joint, vector]) =>
      /^(left|right)(Thumb(Metacarpal|Proximal|Distal)|(Index|Middle|Ring|Little)(Proximal|Intermediate|Distal))$/.test(joint) &&
      boundedVector(vector, Math.PI / 9));
  });
}

function validCourseLeftRest(track, frames) {
  return track === undefined || (Array.isArray(track) && track.length === frames &&
    track.every(row => row === null || (isRecord(row) && unitInterval(row.weight) && row.weight > 0 &&
      typeof row.full_arm === 'boolean' && Array.isArray(row.pose) && row.pose.length === COURSE_LEFT_REST_JOINTS.length &&
      row.pose.every(vector => boundedVector(vector, Math.PI + 1e-6)))));
}

function selectCourseCalibration(clip, bundleSha, stabilizationProfile, avatarSha256, repair) {
  if (repair?.id !== 'v14a-csl-course-calibration-v1' || avatarSha256 !== v14aSha ||
      repair.avatar_sha256 !== avatarSha256 || repair.motion_sha256 !== bundleSha ||
      !['retrieved_word_composition', 'csl_video_aligned_take'].includes(clip.source_kind) || repair.clip_id !== clip.id ||
      stabilizationProfile !== wordProfile || repair.fps !== clip.fps ||
      !Array.isArray(repair.frames) || repair.frames.length !== clip.frames ||
      clip.poses?.length !== clip.frames || !repair.frames.every(validCourseFrame) ||
      !validCourseLeftRest(repair.left_rest, clip.frames)) return null;
  return repair;
}

export function selectContactTrack(clip, bundleSha, stabilizationProfile, avatarSha256, displayRepair) {
  const courseCalibration = selectCourseCalibration(clip, bundleSha, stabilizationProfile, avatarSha256, displayRepair);
  if (avatarSha256 === v14aSha &&
      bundleSha === 'd3fba37bba2dcc21987744466923d22856df41134516c24f3aa0a9c2955a109f' &&
      stabilizationProfile === wordProfile &&
      clip.id === 'words-fb8404d6bc2a7ef11a630e1b' &&
      clip.source_kind === 'retrieved_word_composition' &&
      clip.fps === 30 && clip.frames === 35 && clip.poses?.length === 35) {
    return {
      id: 'v14a-csl-teacher-contact-v1',
      left_rest: courseCalibration?.left_rest,
      frames: Array.from({length: clip.frames}, (_, frame) => {
        // Move the signing hand forward while it passes the face between words
        // and at the beginning of 是. Ease the offset in and out across both contacts.
        const distance = .01 * smooth(17, 22, frame) * (1 - smooth(28, 34, frame));
        const fingerAmount = smooth(29, 34, frame) * Math.PI / 180;
        const bendBlend = smooth(19, 22, frame);
        // The verified final three frames keep the left hand outside the source crop.
        const terminalRest = frame >= 32 && courseCalibration?.left_rest?.[frame] ? smooth(31, 34, frame) : 0;
        if (!distance && !fingerAmount && !bendBlend) return null;
        const correction = {};
        if (distance) correction.right = {offset: [0, 0, distance]};
        if (bendBlend) {
          // The left hand folds back in the source fit as 老师 transitions to 是.
          // Preserve the arm trajectory and the hand's roll with a soft bend limit.
          correction.left = {
            bend: {
              start: (40 - 16 * terminalRest) * Math.PI / 180,
              limit: (50 - 16 * terminalRest) * Math.PI / 180,
              blend: bendBlend,
            },
            forearmTwistShare: (.8 + .04 * terminalRest) * bendBlend,
          };
        }
        if (fingerAmount) {
          correction.fingers = Object.fromEntries(Object.entries(teacherFingerDegrees)
            .map(([joint, vector]) => [joint, vector.map(value => value * fingerAmount)]));
        }
        return correction;
      }),
    };
  }
  if (courseCalibration) return courseCalibration;
  if (bundleSha !== resourceSha || stabilizationProfile !== profile ||
      clip.gesture_refinement?.profile !== profile ||
      Object.entries(source).some(([key, value]) => clip[key] !== value) ||
      clip.poses?.length !== source.frames || clip.refined_poses?.length !== source.frames) return null;
  return {
    id: 'v14a-S000931-contact-v1',
    frames: Array.from({length: source.frames}, (_, i) => {
      // A later fingertip arc crosses the head between keys 44 and 45. Hold a
      // separate, smaller exit through that entire contact; no wrist tilt.
      if (i >= 36 && i <= 54) {
        const distance = .018*Math.max(0, Math.min(1, (i-36)/7, (53-i)/7));
        return {right: {offset: [-distance/Math.SQRT2,0,distance/Math.SQRT2],rotation: [0,0,0]}};
      }
      // Lock one exit for the entire first contact, rather than switching to
      // whichever direction happens to be shortest in the current frame.
      if (i > 30) return null;
      // Hold the exit through frames 10–14. Fitting only the minimum offset at
      // the integer keys lets the actual arm/finger slerp re-enter the head.
      const distance = .06*Math.max(0, Math.min(1, (i-2)/8, (22-i)/8));
      const angle = Math.PI/12 * smooth(0,10,i) * (1-smooth(15,25,i));
      return {right: {
        offset: [-distance/Math.SQRT2,-distance/Math.SQRT2,0],
        rotation: [-angle/Math.SQRT2,angle/Math.SQRT2,0],
      }};
    }),
  };
}
