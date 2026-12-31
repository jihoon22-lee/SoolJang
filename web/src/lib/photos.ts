import { useQueryClient } from "@tanstack/react-query";

/** 대표 이미지나 시음 사진을 함께 보여 주는 화면들. `stats`는 인사이트다. */
const SHOWS_PHOTOS = ["attachments", "products", "bottles", "tastings", "quality", "stats"];

export function useRefreshPhotos() {
  const qc = useQueryClient();
  return () => Promise.all(SHOWS_PHOTOS.map((key) => qc.invalidateQueries({ queryKey: [key] })));
}
