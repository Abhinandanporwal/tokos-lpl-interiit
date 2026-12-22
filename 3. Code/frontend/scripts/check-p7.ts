/* P7: the reconciliation tile printed a rounding residue, $5.82e-11 (CP30). */
import { usdShort } from "../src/lib/ci-store";
const diff = 5.820766091346741e-11;
console.log("before patch :", usdShort(diff));
console.log("after  patch :", usdShort(Math.round(diff * 100) / 100));
for (const v of [0, 0.004, 0.006, 1234.56, -5.82e-11]) {
  console.log(`  usdShort(round(${v}))= ${usdShort(Math.round(v * 100) / 100)}`);
}
