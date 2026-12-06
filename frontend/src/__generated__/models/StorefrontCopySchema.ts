/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
/**
 * A copy of the game the user owns on a store, and how to open it there.
 */
export type StorefrontCopySchema = {
    storefront: string;
    app_id: number;
    playtime_minutes: number;
    last_played_at: (string | null);
    launch_url: string;
    store_url: string;
};

