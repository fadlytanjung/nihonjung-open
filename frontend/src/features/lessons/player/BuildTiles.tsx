import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { motion, useReducedMotion } from "motion/react";
import {
  DndContext,
  DragOverlay,
  MeasuringStrategy,
  PointerSensor,
  TouchSensor,
  closestCenter,
  getFirstCollision,
  pointerWithin,
  rectIntersection,
  useDroppable,
  useSensor,
  useSensors,
  type CollisionDetection,
  type DragEndEvent,
  type DragStartEvent,
} from "@dnd-kit/core";
import { SortableContext, arrayMove, horizontalListSortingStrategy, useSortable } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";

import { t, useLang } from "@/shared/i18n";
import { cn } from "@/shared/lib/cn";

import { lessonTap } from "./effects";
import { TokenTile, type TileState } from "./TokenTiles";

type GradedBuild = { correct: boolean; expected: { order?: (number | string)[] | null } } | null;

/** Map backend `expected.order` (indices or token strings) to token indices. */
function resolveExpectedOrderIndices(order: (number | string)[] | null | undefined, tokens: string[]): number[] | null {
  if (!Array.isArray(order) || order.length === 0) return null;
  const indices: number[] = [];
  for (const item of order) {
    if (typeof item === "number" && Number.isInteger(item) && item >= 0 && item < tokens.length) {
      indices.push(item);
    } else {
      const idx = tokens.indexOf(String(item));
      if (idx === -1) return null;
      indices.push(idx);
    }
  }
  return indices;
}

function answerTileState(pos: number, tokenIndex: number, graded: GradedBuild, expected: number[] | null): TileState {
  if (!graded) return "active";
  if (graded.correct) return "matched";
  if (!expected || pos >= expected.length) return "wrong";
  return tokenIndex === expected[pos] ? "matched" : "wrong";
}

const TILE_BORDER: Record<TileState, string> = {
  neutral: "border-border",
  active: "border-primary bg-primary/5",
  matched: "border-success bg-success/10",
  wrong: "border-error bg-error/10",
};

type Zone = "bank" | "answer";

/** Fisher–Yates shuffle of [0..n); avoids identity when n ≥ 3 so the bank is never pre-solved. */
function shuffledIndices(count: number): number[] {
  if (count <= 0) return [];
  if (count === 1) return [0];
  const a = Array.from({ length: count }, (_, i) => i);
  for (let i = a.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [a[i], a[j]] = [a[j], a[i]];
  }
  if (count >= 3 && a.every((v, idx) => v === idx)) {
    [a[0], a[1]] = [a[1], a[0]];
  }
  return a;
}

const TILE =
  "select-none rounded-2xl border-2 border-b-4 bg-surface px-4 py-2.5 transition-colors active:translate-y-0.5";

function Tile({ id, ja, romaji, state = "neutral", disabled, onTap }: { id: string; ja: string; romaji?: string | null; state?: TileState; disabled?: boolean; onTap: () => void }) {
  const reduce = useReducedMotion();
  const { setNodeRef, attributes, listeners, transform, transition, isDragging } = useSortable({
    id,
    disabled,
    transition: null,
  });
  return (
    <motion.div
      ref={setNodeRef}
      style={{ transform: CSS.Transform.toString(transform), transition: isDragging ? undefined : transition }}
      onClick={onTap}
      animate={!reduce && state === "wrong" ? { x: [0, -6, 6, 0] } : {}}
      transition={{ duration: 0.35 }}
      {...attributes}
      {...listeners}
      className={cn(TILE, "cursor-grab touch-none", TILE_BORDER[state], isDragging && "opacity-30")}
    >
      <TokenTile ja={ja} romaji={romaji} state={state} />
    </motion.div>
  );
}

function Zone({ id, children, className }: { id: Zone; children: React.ReactNode; className?: string }) {
  const { setNodeRef } = useDroppable({ id });
  return <div ref={setNodeRef} className={className}>{children}</div>;
}

/** Word-bank builder with drag-and-drop between the bank and the answer line, plus tap-to-move. All
 * cross-container moves happen on **drag END only** (never in onDragOver) — mutating state mid-drag
 * makes dnd-kit re-measure in a loop ("Maximum update depth exceeded"). A `DragOverlay` renders the
 * dragged tile at natural size. Used by build_sentence + listen_choose. */
export function BuildTiles({
  tokens,
  romaji,
  listen,
  disabled,
  graded,
  onChange,
}: {
  tokens: string[];
  romaji: string[];
  listen: boolean;
  disabled: boolean;
  graded?: GradedBuild;
  onChange: (order: number[] | null) => void;
}) {
  const lang = useLang();
  const [answer, setAnswer] = useState<number[]>([]);
  const [bank, setBank] = useState<number[]>(() => shuffledIndices(tokens.length));
  const [activeId, setActiveId] = useState<number | null>(null);
  const answerRef = useRef(answer);
  const bankRef = useRef(bank);
  const lastOverId = useRef<string | null>(null);
  answerRef.current = answer;
  bankRef.current = bank;
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
    useSensor(TouchSensor, { activationConstraint: { delay: 120, tolerance: 8 } }),
  );
  const measuring = useMemo(
    () => ({ droppable: { strategy: MeasuringStrategy.BeforeDragging } }),
    [],
  );
  const rom = (i: number) => (listen ? null : romaji[i]);
  const expectedIndices = useMemo(
    () => resolveExpectedOrderIndices(graded?.expected.order ?? null, tokens),
    [graded?.expected.order, tokens],
  );

  useEffect(() => {
    onChange(answer.length ? answer : null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [answer]);

  const collisionDetection = useCallback<CollisionDetection>((args) => {
    const pointerCollisions = pointerWithin(args);
    const intersections = pointerCollisions.length > 0 ? pointerCollisions : rectIntersection(args);
    let overId = getFirstCollision(intersections, "id");

    if (overId != null) {
      const zone = String(overId);
      if (zone === "answer" || zone === "bank") {
        const items = zone === "answer" ? answerRef.current : bankRef.current;
        if (items.length > 0) {
          const closest = closestCenter({
            ...args,
            droppableContainers: args.droppableContainers.filter((container) =>
              items.includes(Number(container.id)),
            ),
          });
          overId = closest[0]?.id ?? overId;
        }
      }
      lastOverId.current = String(overId);
      return [{ id: overId }];
    }

    return lastOverId.current ? [{ id: lastOverId.current }] : [];
  }, []);

  const tap = (zone: Zone, i: number) => {
    if (disabled) return;
    lessonTap();
    if (zone === "bank") {
      setBank((b) => b.filter((x) => x !== i));
      setAnswer((a) => [...a, i]);
    } else {
      setAnswer((a) => a.filter((x) => x !== i));
      setBank((b) => [...b, i]);
    }
  };

  const onDragStart = useCallback(({ active }: DragStartEvent) => {
    lastOverId.current = null;
    setActiveId(Number(active.id));
  }, []);

  const onDragCancel = useCallback(() => {
    lastOverId.current = null;
    setActiveId(null);
  }, []);

  const onDragEnd = useCallback(({ active, over }: DragEndEvent) => {
    setActiveId(null);
    lastOverId.current = null;
    if (!over) return;
    const item = Number(active.id);
    const overId = String(over.id);
    const answer = answerRef.current;
    const bank = bankRef.current;
    const fromAnswer = answer.includes(item);
    const toAnswer = overId === "answer" || answer.includes(Number(overId));
    const insertIndex = (arr: number[]) => {
      const at = arr.indexOf(Number(overId));
      return at === -1 ? arr.length : at;
    };

    if (fromAnswer && toAnswer) {
      const oldI = answer.indexOf(item);
      const newI = overId === "answer" ? answer.length - 1 : answer.indexOf(Number(overId));
      if (newI !== -1 && oldI !== newI) setAnswer(arrayMove(answer, oldI, newI));
    } else if (!fromAnswer && !toAnswer) {
      const oldI = bank.indexOf(item);
      const newI = overId === "bank" ? bank.length - 1 : bank.indexOf(Number(overId));
      if (newI !== -1 && oldI !== newI) setBank(arrayMove(bank, oldI, newI));
    } else if (!fromAnswer && toAnswer) {
      const at = insertIndex(answer);
      setBank((b) => b.filter((x) => x !== item));
      setAnswer((a) => { const n = a.filter((x) => x !== item); n.splice(Math.min(at, n.length), 0, item); return n; });
    } else {
      const at = insertIndex(bank);
      setAnswer((a) => a.filter((x) => x !== item));
      setBank((b) => { const n = b.filter((x) => x !== item); n.splice(Math.min(at, n.length), 0, item); return n; });
    }
  }, []);

  return (
    <DndContext
      sensors={sensors}
      measuring={measuring}
      collisionDetection={collisionDetection}
      onDragStart={onDragStart}
      onDragCancel={onDragCancel}
      onDragEnd={onDragEnd}
    >
      <SortableContext items={answer.map(String)} strategy={horizontalListSortingStrategy}>
        <Zone id="answer" className="mb-6 flex min-h-[5rem] flex-wrap items-end gap-2 border-b-2 border-dashed border-border pb-3">
          {answer.length === 0 ? (
            <p className="w-full self-center py-5 text-center text-sm text-text-muted">{t(lang, "lessons.tapToBuild")}</p>
          ) : (
            answer.map((i, pos) => (
              <Tile
                key={i}
                id={String(i)}
                ja={tokens[i]}
                romaji={rom(i)}
                state={answerTileState(pos, i, graded ?? null, expectedIndices)}
                disabled={disabled}
                onTap={() => tap("answer", i)}
              />
            ))
          )}
        </Zone>
      </SortableContext>
      <SortableContext items={bank.map(String)} strategy={horizontalListSortingStrategy}>
        <Zone id="bank" className="flex min-h-[3.5rem] flex-wrap justify-center gap-2">
          {bank.map((i) => <Tile key={i} id={String(i)} ja={tokens[i]} romaji={rom(i)} disabled={disabled} onTap={() => tap("bank", i)} />)}
        </Zone>
      </SortableContext>
      <DragOverlay dropAnimation={null}>
        {activeId != null ? (
          <div className={cn(TILE, "border-primary bg-primary/5 shadow-[var(--shadow-card)]")}>
            <TokenTile ja={tokens[activeId]} romaji={rom(activeId)} state="active" />
          </div>
        ) : null}
      </DragOverlay>
    </DndContext>
  );
}
