// Rebuild generated Windows ICO from the approved regular and small SVG marks.
// Build-time only. Supply an installed sharp package via NODE_PATH when needed.
const fs=require('node:fs/promises'),path=require('node:path');
async function generate({sharp,assets=path.resolve(__dirname,'../renderer/assets/brand'),preview}){
 const sizes=[16,20,24,32,40,48,64,128,256],images=[];
 for(const size of sizes){const svg=await fs.readFile(path.join(assets,size<=32?'app-icon-small.svg':'app-icon.svg'));const png=await sharp(svg).resize(size,size).png().toBuffer();images.push(png);if(preview){await fs.mkdir(preview,{recursive:true});await fs.writeFile(path.join(preview,`icon-${size}.png`),png);}}
 const header=Buffer.alloc(6+16*sizes.length);header.writeUInt16LE(1,2);header.writeUInt16LE(sizes.length,4);let offset=header.length;
 images.forEach((png,i)=>{const o=6+i*16;header[o]=header[o+1]=sizes[i]===256?0:sizes[i];header.writeUInt16LE(1,o+4);header.writeUInt16LE(32,o+6);header.writeUInt32LE(png.length,o+8);header.writeUInt32LE(offset,o+12);offset+=png.length;});
 await fs.writeFile(path.join(assets,'app-icon-windows.ico'),Buffer.concat([header,...images]));return sizes;
}
module.exports={generate};
if(require.main===module)generate({sharp:require('sharp'),preview:process.argv[2]}).then(sizes=>console.log(JSON.stringify({sizes}))).catch(e=>{console.error(e.message);process.exitCode=1;});
