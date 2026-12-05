import { useQuery } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router-dom";

import { adminApi } from "@/entities/admin/api";
import { FullScreenSpinner } from "@/shared/ui/Spinner";
import { ChapterDetail } from "./ChapterDetail";

export function ChapterDetailPage() {
  const { chapterId = "" } = useParams();
  const navigate = useNavigate();
  const chapter = useQuery({
    queryKey: ["admin", "chapter", chapterId],
    queryFn: () => adminApi.getChapter(chapterId),
    enabled: !!chapterId,
  });

  if (chapter.isLoading) return <FullScreenSpinner />;
  if (chapter.isError || !chapter.data) {
    return (
      <div className="space-y-3">
        <button onClick={() => navigate("/admin/chapters")} className="text-sm text-primary hover:underline">
          ← Semua chapter
        </button>
        <p className="text-error">Chapter tidak ditemukan.</p>
      </div>
    );
  }
  return <ChapterDetail chapter={chapter.data} onBack={() => navigate("/admin/chapters")} />;
}
