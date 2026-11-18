const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path');
const {generate}=require('../tools/windows-icon.cjs');
test('official SVG raster generation reproduces every committed ICO image at its declared pixel size',{skip:!process.env.ICON_SHARP_MODULE},async t=>{
 const sharp=require(process.env.ICON_SHARP_MODULE),dir=await fs.mkdtemp(path.join(os.tmpdir(),'Voruvi-icon-'));
 t.after(()=>fs.rm(dir,{recursive:true,force:true}));const assets=path.resolve(__dirname,'../renderer/assets/brand');
 for(const name of ['app-icon.svg','app-icon-small.svg'])await fs.copyFile(path.join(assets,name),path.join(dir,name));
 await generate({sharp,assets:dir});const actual=await fs.readFile(path.join(dir,'app-icon-windows.ico'));
 assert.deepEqual(actual,await fs.readFile(path.join(assets,'app-icon-windows.ico')));
 const count=actual.readUInt16LE(4);assert.equal(count,9);
 for(let i=0;i<count;i++){const o=6+i*16,n=actual[o]||256,length=actual.readUInt32LE(o+8),offset=actual.readUInt32LE(o+12),png=actual.subarray(offset,offset+length);const info=await sharp(png).metadata();assert.equal(info.width,n);assert.equal(info.height,n);assert.equal(info.hasAlpha,true);}
});
