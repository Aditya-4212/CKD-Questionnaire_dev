/**
 * Shared types for the frontend.
 *
 * Server replies are JSON whose exact shape belongs to the backend (FastAPI + Pydantic validate them there).
 * `Json` marks those values where a page reads them; the main records used across pages have their own interfaces.
 */
import type { ReactNode } from "react";

export type Json = any;

export type Role = "admin" | "field";

export interface User {
  id: number;
  username: string;
  full_name: string;
  role: Role;
  active: boolean;
}

export interface AuthStatus {
  needs_setup: boolean;
  login_required: boolean;
  field_login_required: boolean;
}

export type ResponseType = "yes_no" | "number" | "single_choice" | "scale";

/** A question as the Field portal and public form receive it (no evidence or research notes). */
export interface FieldQuestion {
  id: number;
  code: string;
  text: string;
  response_type: ResponseType;
  allow_dont_know: boolean;
  allow_na: boolean;
  domain?: string;
  options: string[];
}

/** A published questionnaire version as the Field portal and public form receive it. */
export interface FieldQuestionnaire {
  version_id: number;
  title: string;
  number: number;
  respondent_group: string;
  group_label: string;
  consent_text: string;
  language: string;
  language_label: string;
  ui: Record<string, string>;
  questions: FieldQuestion[];
}

export interface GeoLocation {
  latitude: number;
  longitude: number;
  accuracy: number | null;
}

export interface FieldSurveySummary {
  id: number;
  respondent_code: string;
  title: string;
  number: number;
  status: "draft" | "submitted";
  answered: number;
  total: number;
  updated_at: string;
  submitted_at: string | null;
  location: GeoLocation | null;
}

export interface FieldSurvey extends FieldSurveySummary {
  questionnaire: FieldQuestionnaire;
  answers: Record<number, string>;
  observation: string;
}

/** Success or error text shown under a form. */
export interface Message {
  text: string;
  error?: boolean;
  /** Set by useAction: shown as a pop-up at the top right that closes by itself (dismiss closes it now). */
  toast?: boolean;
  dismiss?: () => void;
}

/** What the Admin portal gives every page in its sidebar. */
export interface PageProps {
  meta: Json;
  reloadMeta: () => Promise<void>;
  params: Record<string, string>;
  onChange: () => void;
  onOpenField?: () => void;
}

export type TopBarSlot = (right?: ReactNode) => ReactNode;

/** What each of the five study steps (Topic … Publish) receives from the Studies page. */
export interface StepProps {
  study: Json;
  setStudy: (study: Json) => void;
  reload: () => Promise<void>;
  meta: Json;
  next: (step: string) => void;
}

/** A callback passed down as a prop (its arguments are server data or plain values). */
export type Callback = (...args: Json[]) => Json;
