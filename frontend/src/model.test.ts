import {test} from 'node:test';
import assert from 'node:assert/strict';
import {inventoryUrl, normalizedFields, adjustmentInput, EMPTY, MAX_STOCK, locationTree, labelPayload} from './model.ts';
test('search encodes special characters and overlaps by only the look-ahead row',()=>{
 const u=new URL(inventoryUrl(' A&B ','micro board','Drawer #1',2),'http://localhost');
 assert.equal(u.searchParams.get('q'),'A&B');
 assert.equal(u.searchParams.get('category'),'micro board');
 assert.equal(u.searchParams.get('location'),'Drawer #1');
 assert.equal(u.searchParams.get('limit'),'26');
 assert.equal(u.searchParams.get('offset'),'50');
});
test('field normalization trims metadata but rejects missing requirements',()=>{
 assert.deepEqual(normalizedFields({...EMPTY,name:' ESP32 ',category:' Board '}),{...EMPTY,name:'ESP32',category:'Board',low_stock_threshold:0});
 assert.throws(()=>normalizedFields({...EMPTY,name:'x'}));
 assert.throws(()=>normalizedFields({...EMPTY,name:'x',category:'y',notes:'x'.repeat(2001)}));
});
test('adjustments require integer quantities, a reason and valid resulting stock',()=>{
 assert.deepEqual(adjustmentInput('-2',' Used ',5),{delta:-2,reason:'Used'});
 for(const value of ['0','1.2','1e2','','NaN','-6',String(MAX_STOCK+1)]) assert.throws(()=>adjustmentInput(value,'Test',5));
 assert.throws(()=>adjustmentInput('1',' ',5));
 assert.throws(()=>adjustmentInput('1','Test',MAX_STOCK));
});


test('low stock and threshold validation',()=>{
 const u=new URL(inventoryUrl('','','',0,true),'http://localhost');
 assert.equal(u.searchParams.get('low_stock'),'true');
 assert.equal(normalizedFields({...EMPTY,name:'A',category:'B',low_stock_threshold:'12'}).low_stock_threshold,12);
 for(const value of ['-1','1.5','',String(MAX_STOCK+1)])assert.throws(()=>normalizedFields({...EMPTY,name:'A',category:'B',low_stock_threshold:value}));
});
test('storage hierarchy preserves exact leaf filter and branch records',()=>{
 const group=(name:string)=>({name,component_count:1,total_units:2});
 const roots=locationTree([group('Lab'),group('Lab/Shelf A/Drawer 2'),group('Lab/Shelf B'),group('')]);
 assert.equal(roots.length,1);assert.equal(roots[0].group?.name,'Lab');
 assert.equal(roots[0].children[0].children[0].group?.name,'Lab/Shelf A/Drawer 2');
 assert.equal(labelPayload('123'),'LKNZMZD-LAB:123');
});
