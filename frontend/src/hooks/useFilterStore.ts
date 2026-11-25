import { create } from 'zustand';
import type { EventType, Severity } from '@/types/event';

interface FilterState {
  eventType: EventType | '';
  severity: Severity | '';
  busId: string;
  minConfidence: number;
  fromTime: string;
  toTime: string;
  setEventType: (eventType: EventType | '') => void;
  setSeverity: (severity: Severity | '') => void;
  setBusId: (busId: string) => void;
  setMinConfidence: (minConfidence: number) => void;
  setFromTime: (fromTime: string) => void;
  setToTime: (toTime: string) => void;
  resetFilters: () => void;
}

export const useFilterStore = create<FilterState>((set) => ({
  eventType: '',
  severity: '',
  busId: '',
  minConfidence: 0,
  fromTime: '',
  toTime: '',
  setEventType: (eventType) => set({ eventType }),
  setSeverity: (severity) => set({ severity }),
  setBusId: (busId) => set({ busId }),
  setMinConfidence: (minConfidence) => set({ minConfidence }),
  setFromTime: (fromTime) => set({ fromTime }),
  setToTime: (toTime) => set({ toTime }),
  resetFilters: () =>
    set({
      eventType: '',
      severity: '',
      busId: '',
      minConfidence: 0,
      fromTime: '',
      toTime: '',
    }),
}));
