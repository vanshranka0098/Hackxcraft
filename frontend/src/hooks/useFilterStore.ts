import { create } from 'zustand';
import type { EventType, Severity } from '@/types/event';

interface FilterState {
  eventType: EventType | '';
  severity: Severity | '';
  busId: string;
  minConfidence: number;
  setEventType: (eventType: EventType | '') => void;
  setSeverity: (severity: Severity | '') => void;
  setBusId: (busId: string) => void;
  setMinConfidence: (minConfidence: number) => void;
  resetFilters: () => void;
}

export const useFilterStore = create<FilterState>((set) => ({
  eventType: '',
  severity: '',
  busId: '',
  minConfidence: 0,
  setEventType: (eventType) => set({ eventType }),
  setSeverity: (severity) => set({ severity }),
  setBusId: (busId) => set({ busId }),
  setMinConfidence: (minConfidence) => set({ minConfidence }),
  resetFilters: () =>
    set({
      eventType: '',
      severity: '',
      busId: '',
      minConfidence: 0,
    }),
}));
