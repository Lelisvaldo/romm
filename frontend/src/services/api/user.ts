import type {
  Body_add_user_api_users_post as AddUserInput,
  Body_create_user_from_invite_api_users_register_post as RegisterUserInput,
  Body_refresh_retro_achievements_api_users__id__ra_refresh_post as RefreshRetroAchievementsInput,
  InviteLinkSchema,
  SteamLoginSchema,
  StorefrontAccountSchema,
  StorefrontLoginSchema,
  StorefrontShowcaseSchema,
  TaskExecutionResponse,
  UserSchema,
} from "@/__generated__";
import api from "@/services/api";

export const userApi = api;

async function createUser({
  username,
  password,
  email,
  role,
}: {
  username: string;
  password: string;
  email: string;
  role: string;
}) {
  const payload: AddUserInput = { username, password, email, role };
  return api.post<UserSchema>("/users", payload);
}

async function createInviteLink({
  role,
  expiration,
}: {
  role: string;
  expiration?: number;
}) {
  const params: Record<string, string | number> = { role };
  if (expiration !== undefined) {
    params.expiration = expiration;
  }
  return api.post<InviteLinkSchema>("/users/invite-link", {}, { params });
}

async function registerUser(
  username: string,
  email: string,
  password: string,
  token: string,
) {
  const payload: RegisterUserInput = { username, email, password, token };
  return api.post<UserSchema>("/users/register", payload);
}

async function fetchUsers() {
  return api.get<UserSchema[]>("/users");
}

async function fetchUser(user: Pick<UserSchema, "id">) {
  return api.get<UserSchema>(`/users/${user.id}`);
}

async function fetchCurrentUser() {
  return api.get<UserSchema | null>("/users/me");
}

async function updateUser({
  id,
  avatar,
  ...attrs
}: Partial<UserSchema> & {
  avatar?: File;
  password?: string;
  current_password?: string | undefined;
}) {
  return api.put<UserSchema>(
    `/users/${id}`,
    {
      avatar: avatar || null,
      username: attrs.username,
      password: attrs.password,
      current_password: attrs.current_password,
      email: attrs.email,
      enabled: attrs.enabled,
      role: attrs.role,
      ra_username: attrs.ra_username,
      ui_settings: attrs.ui_settings,
    },
    {
      headers: {
        "Content-Type": avatar
          ? "multipart/form-data"
          : "application/x-www-form-urlencoded",
      },
    },
  );
}

async function deleteUser(user: UserSchema) {
  return api.delete(`/users/${user.id}`);
}

async function refreshRetroAchievements({
  id,
  incremental = false,
}: {
  id: number;
  incremental?: boolean;
}) {
  const payload: RefreshRetroAchievementsInput = { incremental };
  return api.post<void>(`/users/${id}/ra/refresh`, payload);
}

async function startSteamLogin({ id, next }: { id: number; next: string }) {
  return api.get<SteamLoginSchema>(`/users/${id}/steam/login`, {
    params: { next },
  });
}

async function unlinkSteamAccount({ id }: { id: number }) {
  return api.delete<UserSchema>(`/users/${id}/steam`);
}

async function syncSteamLibrary({ id }: { id: number }) {
  return api.post<TaskExecutionResponse>(`/users/${id}/steam/sync`);
}

async function fetchStorefrontAccounts({ id }: { id: number }) {
  return api.get<StorefrontAccountSchema[]>(`/users/${id}/storefronts`);
}

async function fetchStorefrontShowcases({ id }: { id: number }) {
  return api.get<StorefrontShowcaseSchema[]>(
    `/users/${id}/storefronts/showcase`,
  );
}

async function fetchGogAccount({ id }: { id: number }) {
  return api.get<StorefrontAccountSchema | null>(`/users/${id}/gog`);
}

async function startGogLogin({ id }: { id: number }) {
  return api.get<StorefrontLoginSchema>(`/users/${id}/gog/login`);
}

async function linkGogAccount({
  id,
  address,
}: {
  id: number;
  address: string;
}) {
  return api.post<StorefrontAccountSchema>(`/users/${id}/gog`, { address });
}

async function unlinkGogAccount({ id }: { id: number }) {
  return api.delete(`/users/${id}/gog`);
}

async function syncGogLibrary({ id }: { id: number }) {
  return api.post<TaskExecutionResponse>(`/users/${id}/gog/sync`);
}

async function fetchEpicAccount({ id }: { id: number }) {
  return api.get<StorefrontAccountSchema | null>(`/users/${id}/epic`);
}

async function startEpicLogin({ id }: { id: number }) {
  return api.get<StorefrontLoginSchema>(`/users/${id}/epic/login`);
}

async function linkEpicAccount({ id, code }: { id: number; code: string }) {
  return api.post<StorefrontAccountSchema>(`/users/${id}/epic`, { code });
}

async function unlinkEpicAccount({ id }: { id: number }) {
  return api.delete(`/users/${id}/epic`);
}

async function syncEpicLibrary({ id }: { id: number }) {
  return api.post<TaskExecutionResponse>(`/users/${id}/epic/sync`);
}

async function fetchXboxAccount({ id }: { id: number }) {
  return api.get<StorefrontAccountSchema | null>(`/users/${id}/xbox`);
}

async function startXboxLogin({ id }: { id: number }) {
  return api.get<StorefrontLoginSchema>(`/users/${id}/xbox/login`);
}

async function linkXboxAccount({ id, code }: { id: number; code: string }) {
  return api.post<StorefrontAccountSchema>(`/users/${id}/xbox`, { code });
}

async function unlinkXboxAccount({ id }: { id: number }) {
  return api.delete(`/users/${id}/xbox`);
}

async function fetchBattlenetAccount({ id }: { id: number }) {
  return api.get<StorefrontAccountSchema | null>(`/users/${id}/battlenet`);
}

async function linkBattlenetAccount({
  id,
  pasted,
}: {
  id: number;
  pasted: string;
}) {
  return api.post<StorefrontAccountSchema>(`/users/${id}/battlenet`, {
    pasted,
  });
}

async function unlinkBattlenetAccount({ id }: { id: number }) {
  return api.delete(`/users/${id}/battlenet`);
}

async function syncBattlenetLibrary({ id }: { id: number }) {
  return api.post<TaskExecutionResponse>(`/users/${id}/battlenet/sync`);
}

async function fetchEaAccount({ id }: { id: number }) {
  return api.get<StorefrontAccountSchema | null>(`/users/${id}/ea`);
}

async function linkEaAccount({ id, pasted }: { id: number; pasted: string }) {
  return api.post<StorefrontAccountSchema>(`/users/${id}/ea`, {
    pasted,
  });
}

async function unlinkEaAccount({ id }: { id: number }) {
  return api.delete(`/users/${id}/ea`);
}

async function syncEaLibrary({ id }: { id: number }) {
  return api.post<TaskExecutionResponse>(`/users/${id}/ea/sync`);
}

async function fetchUbisoftAccount({ id }: { id: number }) {
  return api.get<StorefrontAccountSchema | null>(`/users/${id}/ubisoft`);
}

async function linkUbisoftAccount({
  id,
  pasted,
}: {
  id: number;
  pasted: string;
}) {
  return api.post<StorefrontAccountSchema>(`/users/${id}/ubisoft`, {
    pasted,
  });
}

async function unlinkUbisoftAccount({ id }: { id: number }) {
  return api.delete(`/users/${id}/ubisoft`);
}

async function syncUbisoftLibrary({ id }: { id: number }) {
  return api.post<TaskExecutionResponse>(`/users/${id}/ubisoft/sync`);
}

async function syncXboxLibrary({ id }: { id: number }) {
  return api.post<TaskExecutionResponse>(`/users/${id}/xbox/sync`);
}

async function fetchSteamLibrary({ id }: { id: number }) {
  return api.get<number[]>(`/users/${id}/steam/library`);
}

export default {
  createUser,
  createInviteLink,
  registerUser,
  fetchUsers,
  fetchUser,
  fetchCurrentUser,
  updateUser,
  deleteUser,
  refreshRetroAchievements,
  startSteamLogin,
  unlinkSteamAccount,
  syncSteamLibrary,
  fetchSteamLibrary,
  fetchStorefrontAccounts,
  fetchStorefrontShowcases,
  fetchGogAccount,
  startGogLogin,
  linkGogAccount,
  unlinkGogAccount,
  syncGogLibrary,
  fetchEpicAccount,
  startEpicLogin,
  linkEpicAccount,
  unlinkEpicAccount,
  syncEpicLibrary,
  fetchXboxAccount,
  startXboxLogin,
  linkXboxAccount,
  unlinkXboxAccount,
  syncXboxLibrary,
  fetchBattlenetAccount,
  fetchEaAccount,
  fetchUbisoftAccount,
  linkBattlenetAccount,
  linkEaAccount,
  linkUbisoftAccount,
  unlinkBattlenetAccount,
  unlinkEaAccount,
  unlinkUbisoftAccount,
  syncBattlenetLibrary,
  syncEaLibrary,
  syncUbisoftLibrary,
};
