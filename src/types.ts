export type MetricName = "TEMPO" | "DENSITY" | "RAW" | "WARMTH";

export interface Genre {
  id: string;
  name: string;
  parent: string;
  x: number;
  y: number;
  summary: string;
  tags: string[];
  metrics: Record<MetricName, number>;
  artists: string[];
  source: string;
  artistSources: string[];
}

export interface Cluster {
  name: string;
  x: number;
  y: number;
  source: string;
}

export interface GenreDataset {
  generatedAt: string;
  source: string;
  sourceLists: Array<{ macro: string; title: string; url: string }>;
  metricMethod: string;
  clusters: Cluster[];
  genres: Genre[];
}
