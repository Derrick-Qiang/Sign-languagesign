import test from 'node:test';
import assert from 'node:assert/strict';
import {effectiveRegionRect,EFFECTIVE_SIDE_RATIO} from '../slbridge/animation/web/communication/selection.mjs';

test('effective_region_is_centred_432_of_512_inside_a_square_host',()=>{
  assert.equal(EFFECTIVE_SIDE_RATIO,432/512);
  assert.deepEqual(effectiveRegionRect(512,512),{x:40,y:40,width:432,height:432});
});

test('effective_region_accounts_for_the_letterbox_band_of_a_wide_host',()=>{
  const side=500,inner=side*432/512;
  const rect=effectiveRegionRect(800,500);
  assert.equal(rect.width,inner);
  assert.equal(rect.height,inner);
  assert.equal(rect.x,(800-side)/2+(side-inner)/2);
  assert.equal(rect.y,(500-side)/2+(side-inner)/2);
});

test('effective_region_rejects_non_positive_or_non_finite_dimensions',()=>{
  for(const [width,height] of [[0,512],[512,0],[-1,512],[NaN,512],[512,Infinity]]){
    assert.equal(effectiveRegionRect(width,height),null);
  }
});