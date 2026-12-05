import type { ExerciseAdmin } from "@/entities/admin/types";
import { TYPE_LABEL } from "@/entities/admin/types";
import type { Exercise, ExerciseContent, ExerciseType } from "@/entities/lessons/types";
import { ExerciseView } from "@/features/lessons/player/ExerciseView";
import { t, useLang } from "@/shared/i18n";

function toPreviewExercise(ex: ExerciseAdmin): Exercise {
  return {
    id: ex.id,
    type: ex.type as ExerciseType,
    skill: ex.skill,
    content: ex.content as ExerciseContent,
    audio_asset_ids: [],
  };
}

/** Renders the learner lesson UI (pre-submit) for admin review — tiles, blanks, audio, etc. */
export function ExercisePreview({ ex }: { ex: ExerciseAdmin }) {
  const lang = useLang();
  const exercise = toPreviewExercise(ex);
  const typeLabel = TYPE_LABEL[ex.type] ?? ex.type;

  return (
    <div className="overflow-hidden rounded-xl border border-border bg-bg-app shadow-card">
      <div className="border-b border-border bg-surface-2 px-4 py-2">
        <p className="text-xs font-semibold uppercase tracking-wide text-text-muted">
          Preview learner UI · {typeLabel}
        </p>
      </div>
      <div className="px-5 py-8">
        <div className="mx-auto flex max-w-[480px] flex-col gap-8">
          <h2 className="text-center text-xl font-bold text-text">
            {t(lang, `lessons.inst.${ex.type}` as "lessons.inst.mcq")}
          </h2>
          <ExerciseView
            key={ex.id}
            exercise={exercise}
            disabled={false}
            graded={null}
            preview
            onChange={() => {}}
            onAutoSubmit={() => {}}
          />
        </div>
      </div>
    </div>
  );
}
