import {test} from 'node:test';
import assert from 'node:assert/strict';
import {inventoryUrl, normalizedFields, adjustmentInput, EMPTY, MAX_STOCK} from './model.ts';
test('search encodes special characters and overlaps by only the look-ahead row',()=>{
 const u=new URL(inventoryUrl(' A&B ','micro board','Drawer #1',2),'http://localhost');
 assert.equal(u.searchParams.get('q'),'A&B');
 assert.equal(u.searchParams.get('category'),'micro board');
 assert.equal(u.searchParams.get('location'),'Drawer #1');
 assert.equal(u.searchParams.get('limit'),'26');
 assert.equal(u.searchParams.get('offset'),'50');
});
test('field normalization trims metadata but rejects missing requirements',()=>{
 assert.deepEqual(normalizedFields({...EMPTY,name:' ESP32 ',category:' Board '}),{...EMPTY,name:'ESP32',category:'Board'});
 assert.throws(()=>normalizedFields({...EMPTY,name:'x'}));
 assert.throws(()=>normalizedFields({...EMPTY,name:'x',category:'y',notes:'x'.repeat(2001)}));
});
test('adjustments require integer quantities, a reason and valid resulting stock',()=>{
 assert.deepEqual(adjustmentInput('-2',' Used ',5),{delta:-2,reason:'Used'});
 for(const value of ['0','1.2','1e2','','NaN','-6',String(MAX_STOCK+1)]) assert.throws(()=>adjustmentInput(value,'Test',5));
 assert.throws(()=>adjustmentInput('1',' ',5));
 assert.throws(()=>adjustmentInput('1','Test',MAX_STOCK));
});
