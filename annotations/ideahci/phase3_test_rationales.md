# Alasan uji Fase IDEAHCI-3 (13 alasan)

Tandai klaim di setiap alasan sesuai `docs/ideahci/PHASE3_CODEBOOK.md`, lalu isi `annotations/ideahci/phase3_annotations.csv`. Teks di bawah disalin apa adanya dari artifact pilot 2.

## 1. `pilot2:none:1`

```text
Satwika dominates due to Yudhistira's healing and Arjuna's high damage. To balance, I must weaken Satwika's sustain and offensive pressure while boosting Rajasika's consistency without breaking lore. I reduce stw_yudhistira_heal (L16/L17 affected if mean drops too low, but we target specific thresholds), lower stw_arjuna_pasupati_dmg to meet L4 ceiling more tightly, and increase rjs_karna_dmg to challenge Satwika. Crucially, I must ensure L4 holds: max enemy dmg <= Arjuna dmg + 15. Current max is Karna (60). If I raise Karna, I must raise Arjuna. However, Satwika wins because Karna's recoil kills him or he trades poorly against healing. Actually, looking at the win rates, Satwika wins almost every time against Rajasika. This implies Rajasika is too weak (low HP/Dmg) or Satwika is too strong. I will lower Satwika HP/Dmg slightly and raise Rajasika Karna Dmg to create a trade-off where Rajasika can win, while ensuring L4 isn't violated by checking if Arjuna's damage covers the new Karna damage + 15 buffer? No, L4 says Arjuna dmg >= max_enemy_dmg - 15. If I raise Karna dmg from 60 to say 62, and keep Arjuna at 50, 50 >= 62-15 (47) holds. Wait, 50 >= 62 is false. L4 requires Arjuna's damage to be high enough to counter the strongest opponent. If I raise Karna's dmg, I must raise Arjuna's dmg too? No, L4 says `Pasupati + 15 >= max`. So if max increases, Pasupati must increase or stay same but satisfy inequality. Current: 50 >= 60-15 (45). True. If I change Karna to 62, 50 >= 62-15 (47) is True. So I can raise Karna dmg up to 65 without raising Arjuna, as long as Arjuna + 15 >= new_max. Max enemy is currently Karna (60). If I set Karna to 65, then 50+15=65 >= 65 holds. This allows Rajasika to be more threatening. To fix Satwika dominance, I will lower Satwika HP and Arjuna damage slightly to reduce their board presence, while raising Rajasika Karna damage to make him viable against healing.
```

## 2. `pilot2:sim:4`

```text
Proposal 1 makes Satwika too strong against RajasiKA. Proposal 3 showed that lowering Satwika HP to 90 creates parity but breaks Lore L1 (Yudhistira > Arjuna HP) and L8 (Karna < Yudhistira HP). We must lower Satwika HP just enough to fix the Satwika vs RajasiKA dominance while keeping Karna below Yudhistira. Reducing stw_yudhistira_hp from 120 to 105 satisfies Lore constraints, weakens Satwika's survivability against RajasiKA (balancing that matchup), and slightly hurts Satwika vs Tamasika, moving the average closer to 33% per faction without triggering a new threshold where Karna outpowers Yudhistira.
```

## 3. `pilot2:sim:5`

```text
Proposal 1 leaves Satwika dominant due to Yudhistira's high HP (120) and Arjuna's strong defense (DR=18), making RajasiKA fragile against both. To balance, I reduce stw_yudhistira_hp from 120 to 90 (lowering Satwika avg HP for L16/L17 compliance and reducing raw durability). I also lower stw_arjuna_pasupati_dmg from 50 to 45 to weaken Satwika's primary burst, allowing RajasiKA and TamasiKA more breathing room. These changes directly address the massive win rate disparity by nerfing the top tier without breaking lore constraints like L1 or L2.
```

## 4. `pilot2:sim:7`

```text
Proposal 1 leaves Satwika dominant due to Yudhistira's high HP (120) enabling Arjuna's burst. To balance against Rajasika, we reduce stw_yudhistira_hp to the floor (90), forcing a longer duel where Rajasika's attrition becomes viable. Against Tamasika, Satwika still holds an edge; lowering stw_arjuna_pasupati_dmg from 50 to 45 weakens their one-shot potential, helping Tamasika close the gap in that matchup. These changes directly address the largest deviations observed.
```

## 5. `pilot2:sim:8`

```text
Proposal 1 shows Satwika dominance due to high HP (120) vs RajasiKA's weaker Balarama. To balance, I reduce Satwika Yudhistira HP from 120 to 90 (min range), forcing reliance on Arjuna's damage. Simultaneously, I increase RajasiKA Karna damage from 62 to 65 (max range) and decrease recoil from 12 to 5 to lower self-damage risk, making RajasiKA a more consistent threat against Satwika. This narrows the gap without breaking lore constraints like L8 (Karna HP < Yudhistira HP if Yudhistira stays high, but here we drop Yudhistira first; wait, if Yudhistira drops to 90 and Karna is 90, L8 fails. Correction: Drop Yudhistira to 105? No, need more impact. Let's re-eval: If Satwika HP is 120, L8 requires Karna < 120. Current Karna is 90. That holds. So dropping Satwika HP to 105 or 110 might be safer. However, Proposal 3 showed HP 90 worked for balance but failed other constraints? No, Proposal 3 had Satwika 49%, RajasiKA 42%. It was close but not balanced enough against Tamasika. The main issue in P1 is Satwika vs RajasiKA (96%). I must weaken Satwika or strengthen RajasiKA significantly. Let's lower Satwika HP to 105 and raise Karna dmg to 65. But L8: 90 < 105 holds. L14: Duryodana 130 >= Arjuna 110 holds. This should work.
```

## 6. `pilot2:sim:9`

```text
Proposal 1 shows Satwika dominance against Rajasika. To balance S vs R, I will increase Rajasika's offensive pressure by raising Karna's damage to 64 and Balarama's damage to 38, while slightly reducing Yudhistira's HP to 115 (still > Arjuna) and Dr to 17. This targets the specific matchup weakness without breaking Lore L1 or L2.
```

## 7. `pilot2:sim:10`

```text
Proposal 9 shows Satwika dominance (69.3%) against Rajasika (30.2%). To balance this without breaking L4 or L8, I will lower stw_yudhistira_hp from 115 to 105 and raise rjs_balarama_dmg from 38 to 45. This reduces Satwika's survivability slightly while boosting Rajasika's direct damage potential, narrowing the matchup gap without violating lore constraints like L4 (Pasupata still dominates) or L8 (Karna HP remains below Yudhishthira's new HP).
```

## 8. `pilot2:sim_lore:4`

```text
Proposal 2 suffers from Satwika's excessive survivability and RajasiKA's high burst. To balance, I will lower Satwika's Arjuna HP (110->90) to reduce the health pool advantage against RajasiKA, while keeping Yudhishthira's HP at 125 to satisfy L1 and L8 constraints relative to the new Arjuna HP. Simultaneously, I will slightly increase RajasiKA's Balarama damage (45->46) to narrow the gap against Satwika's healing output without violating L6 or L10. These adjustments target the specific matchup skewness identified in Proposal 2.
```

## 9. `pilot2:sim_lore:5`

```text
Proposal 4 shows Satwika still dominant (59.0% avg win rate) due to high HP/DR buffer against Rajasika burst. To balance, I reduce stw_yudhistira_hp from 125 to 90 (min range) and stw_arjuna_hp from 90 to 80 (min range), weakening Satwika's durability while keeping L1/L8 valid via Arjuna's damage scaling. This forces Satwika into a more aggressive playstyle, lowering their win rate against Rajasika and Tamasika. I also slightly increase Rajasika output by raising rjs_balarama_dmg to 45 (max) to pressure Satwika further, ensuring L6 holds. These shifts should pull average win rates closer to the ideal ~33% per matchup.
```

## 10. `pilot2:sim_lore:6`

```text
Proposal 4 shows Satwika still dominant (59.0% avg) due to Arjuna's high Pasupati damage (50) and Karna's recoil being too low (8), allowing RajasiKA to win too easily against them. To balance, I will increase RajasiKA's survivability by raising Balarama HP from 70 to 95 (closer to Satwika max) and Karna HP from 95 to 100 (maxing it to withstand Arjuna). Simultaneously, I will reduce Satwika's raw power by lowering Arjuna's Pasupati damage from 50 to 45. This narrows the gap between factions without violating L4 (45 + 15 = 60 >= 60) or L8 (Karna 100 > Yudhishthira 125 is false, so I must ensure Karna HP < 125). Wait, L8 requires Karna HP < Yudhishthira HP. Current YH=125, new K=100 satisfies L8. The logic holds: Satwika loses some burst, RajasiKA gains tankiness, moving win rates closer to parity.
```

## 11. `pilot2:sim_lore:7`

```text
Proposal 4 shows Satwika dominance (59.0%) due to Arjuna's high HP relative to Rajasika characters. To balance, I lower stw_arjuna_hp from 90 to 80 (within range) and increase rjs_karna_dmg from 60 to 65. This weakens Satwika's defensive anchor while boosting Rajasika's offensive threat against both factions, reducing the largest deviation from 50%.
```

## 12. `pilot2:sim_lore:8`

```text
Proposal 7 shows Satwika is strong against Rajasika but weak against Tamasika. To balance this, I will increase RajasiKA's durability (Balarama HP) to close the gap against Satwika, and slightly boost Tamasika's Angkara damage to improve their performance against Satwika without breaking Lore L4. Specifically: rjs_balarama_hp 70->85, tms_duryodana_angkara_dmg 40->42. This aims to bring all win rates closer to the 33% target for a three-way balance.
```

## 13. `pilot2:sim_lore:10`

```text
Proposal 7 shows Satwika dominance (56.4%) vs Rajasi/Tamasika parity. Satwika wins due to Yudhistira's high HP (125) outliving Rajasi Karna (95). To balance, I must lower Satwika HP or raise Rajasi HP without breaking L8/Karna constraints. Proposal 7 uses stw_yudhistira_hp=125 and rjs_karna_hp=95. Reducing Yudhistira to min range (90) breaks L1/L8 if Karna stays >90. Raising Karna to max (100) breaks L8. I must lower Yudhistira while keeping him above 90+epsilon? No, L1 is strict integer >. If Karna=100, Yudi must be 101+. But Yudi max is 150. Let's try lowering Yudi to 91 (still >80) and raising Karna to 96? Wait, Proposal 7 has Karna=95. Raising Karna helps Rajasi. Lowering Yudi hurts Satwika. Best move: Raise Karna HP to 100 (max allowed) to increase Rajasi durability against Satwika's burst. Also lower Yudhistira HP slightly? No, L8 requires Yudi > Karna. If Karna=100, Yudi must be 101+. Current Yudi=125. This is valid. Raising Karna to 100 makes Rajasi harder to kill, reducing Satwika win rate against Rajasi. I will set rjs_karna_hp to 100. I will also slightly lower stw_yudhistira_hp to 91 (min allowed is 90, but need >100 for L8 if Karna=100). Wait, range is 90-150. If Karna=100, Yudi must be >=101. I will set stw_yudhistira_hp to 101 (min valid >100) and rjs_karna_hp to 100. This tightens the HP gap, potentially reducing Satwika's kill speed advantage.
```
