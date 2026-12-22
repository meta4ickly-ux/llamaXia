# Sculta test-cook receipt — War Gem twin cannon (Dec 20, 2026)

Verdict: **PASS, satisfied after 2 iterations.** Local only, Pay OFF, nothing outward.

## Source verified before run
- npm `sculta-3d@0.4.7`, repository `git+https://github.com/wrong-nebula/sculta.git`, license GPL-3.0-or-later (npm registry metadata).
- Ran zero-install WASM via `npx -y sculta-3d` with npm cache in `/tmp/sculta-npm-cache`. No global install, no MCP wiring, no skill install.
- `sculta --version` → `sculta 0.4.7`

## Iterations
1. V1 (367 chars): 4 parts, all WT=ok NM=0, 99.47ms eval — but preview showed gem floating above mount and cannon clipping gem. Rejected visually.
2. V2 (687 chars): seated faceted War Gem on octagonal pedestal, twin barrels clear of core, collars + struts, bolt-hole mount. Preview clean in F/R/T/ISO. Accepted.

## V2 receipt
- Command: `npx -y sculta-3d eval --strict --scene --out war-gem-cannon.glb --render war-gem-cannon.png --draw war-gem-cannon.svg < war-gem-cannon.sculta`
- Result: `OK [155.93ms] parts=9 unit=mm`, every part WT=ok NM=0 B=0 (barrels g=1 bore, mount g=4 bolt holes).
- Overall size: 72 × 55 × 46 mm (mount 72×48×6, gem 30×30×34).
- Outputs: GLB 38K, PNG preview 74K, SVG blueprint 164K.
- SHA256: script `23a2bdac8e8586301c116fc97e57f3341436ea75727cce053df707ff14f525a5`, GLB `0f9099c5f28eb563175fce9b71ad15d3a4f1f36e6c9c81f6c3ba255d33f9b104`, PNG `17ad0bc02b301fc74d13ea732e1e60f5bcdcc2137db8819d1171ba6007c49cc6`.

## Token measure (measured chars, token est. labeled)
- Script: 687 chars / 109 words ≈ 172 tokens at chars/4 estimate (no tokenizer installed; estimate, not exact).
- `sculta spec` core reference: 1,873 chars ≈ 468 tokens est. — matches project's ~485-token claim closely.
- Eval receipt: ~1.4K chars compact WT/NM/vol/bbox per part.
- No Blender baseline was run here, so no "15x" claim is made from this cook. What is proven: a 9-part watertight assembly from a 687-char pipe script, strict rollback available, no GPU.

## Limits held
- GPL-3.0: test/use fine, check before bundling into anything sold. Gumroad kit untouched.
- Hard-surface props lane only; not avatar faces / Chapter video / artistic Blender.
- Push: local commit prepared only; no push without explicit pilot go naming push.
