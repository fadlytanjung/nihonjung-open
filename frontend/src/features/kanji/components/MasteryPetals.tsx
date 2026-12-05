import { masteryTierFromCard } from "@/features/kanji/model/types";

export function MasteryPetals({ tier }: { tier: number }) {
  return (
    <div aria-label={`Mastery ${tier} of 5`} className="flex justify-center gap-0.5">
      {Array.from({ length: 5 }, (_, n) => (
        <span key={n} className={n < tier ? "opacity-100" : "opacity-25"} aria-hidden>
          🌸
        </span>
      ))}
    </div>
  );
}

export function MasteryPetalsFromState({ fsrsState }: { fsrsState: Record<string, unknown> }) {
  const stability = Number(fsrsState.stability ?? 0);
  let tier = 0;
  if (stability > 0) {
    if (stability < 1) tier = 1;
    else if (stability < 7) tier = 2;
    else if (stability < 21) tier = 3;
    else if (stability < 60) tier = 4;
    else tier = 5;
  }
  return <MasteryPetals tier={tier} />;
}

export { masteryTierFromCard };
