export type Json =
  | string
  | number
  | boolean
  | null
  | { [key: string]: Json | undefined }
  | Json[];

/**
 * Typed PostgreSQL database contract aligned with `supabase/migrations/20261210000100_initial_schema.sql`.
 * Replace with automated output via `supabase gen types typescript` once migrations are applied to a live DB.
 */
export interface Database {
  public: {
    Tables: {
      profiles: {
        Row: {
          id: string;
          full_name: string | null;
          avatar_path: string | null;
          preferred_currency: string;
          preferred_locale: string;
          created_at: string;
          updated_at: string;
        };
        Insert: {
          id: string;
          full_name?: string | null;
          avatar_path?: string | null;
          preferred_currency?: string;
          preferred_locale?: string;
          created_at?: string;
          updated_at?: string;
        };
        Update: {
          id?: string;
          full_name?: string | null;
          avatar_path?: string | null;
          preferred_currency?: string;
          preferred_locale?: string;
          created_at?: string;
          updated_at?: string;
        };
        Relationships: [];
      };
      interior_styles: {
        Row: {
          id: string;
          slug: string;
          name: string;
          description: string;
          category: "Indian" | "International" | "Aesthetic";
          image_path: string | null;
          is_active: boolean;
          sort_order: number;
          created_at: string;
          updated_at: string;
        };
        Insert: {
          id?: string;
          slug: string;
          name: string;
          description: string;
          category: "Indian" | "International" | "Aesthetic";
          image_path?: string | null;
          is_active?: boolean;
          sort_order?: number;
          created_at?: string;
          updated_at?: string;
        };
        Update: {
          id?: string;
          slug?: string;
          name?: string;
          description?: string;
          category?: "Indian" | "International" | "Aesthetic";
          image_path?: string | null;
          is_active?: boolean;
          sort_order?: number;
          created_at?: string;
          updated_at?: string;
        };
        Relationships: [];
      };
      projects: {
        Row: {
          id: string;
          user_id: string;
          title: string;
          description: string | null;
          status: "draft" | "active" | "archived";
          created_at: string;
          updated_at: string;
        };
        Insert: {
          id?: string;
          user_id: string;
          title: string;
          description?: string | null;
          status?: "draft" | "active" | "archived";
          created_at?: string;
          updated_at?: string;
        };
        Update: {
          id?: string;
          user_id?: string;
          title?: string;
          description?: string | null;
          status?: "draft" | "active" | "archived";
          created_at?: string;
          updated_at?: string;
        };
        Relationships: [];
      };
      rooms: {
        Row: {
          id: string;
          project_id: string;
          name: string;
          room_type:
            | "living_room"
            | "bedroom"
            | "kitchen"
            | "dining_room"
            | "home_office"
            | "bathroom"
            | "balcony"
            | "other";
          original_image_path: string | null;
          preferred_style_id: string | null;
          budget_min: number | null;
          budget_max: number | null;
          currency: string;
          design_notes: string | null;
          created_at: string;
          updated_at: string;
        };
        Insert: {
          id?: string;
          project_id: string;
          name: string;
          room_type:
            | "living_room"
            | "bedroom"
            | "kitchen"
            | "dining_room"
            | "home_office"
            | "bathroom"
            | "balcony"
            | "other";
          original_image_path?: string | null;
          preferred_style_id?: string | null;
          budget_min?: number | null;
          budget_max?: number | null;
          currency?: string;
          design_notes?: string | null;
          created_at?: string;
          updated_at?: string;
        };
        Update: {
          id?: string;
          project_id?: string;
          name?: string;
          room_type?:
            | "living_room"
            | "bedroom"
            | "kitchen"
            | "dining_room"
            | "home_office"
            | "bathroom"
            | "balcony"
            | "other";
          original_image_path?: string | null;
          preferred_style_id?: string | null;
          budget_min?: number | null;
          budget_max?: number | null;
          currency?: string;
          design_notes?: string | null;
          created_at?: string;
          updated_at?: string;
        };
        Relationships: [
          {
            foreignKeyName: "rooms_project_id_fkey";
            columns: ["project_id"];
            isOneToOne: false;
            referencedRelation: "projects";
            referencedColumns: ["id"];
          },
          {
            foreignKeyName: "rooms_preferred_style_id_fkey";
            columns: ["preferred_style_id"];
            isOneToOne: false;
            referencedRelation: "interior_styles";
            referencedColumns: ["id"];
          },
        ];
      };
    };
    Views: Record<string, never>;
    Functions: Record<string, never>;
    Enums: Record<string, never>;
    CompositeTypes: Record<string, never>;
  };
}
