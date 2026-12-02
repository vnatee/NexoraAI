import React, { useEffect, useMemo, useState } from "react";
import {
    Box,
    Typography,
    Divider,
    Paper,
    Stack,
    Button,
    IconButton,
    Dialog,
    DialogTitle,
    DialogContent,
    DialogActions,
    TextField,
    Checkbox,
    Skeleton,
    Alert,
    Avatar,
    Chip,
    Menu,
    MenuItem,
    FormControl,
    FormControlLabel,
    FormLabel,
    Radio,
    RadioGroup
} from "@mui/material";
import AddIcon from "@mui/icons-material/Add";
import VisibilityIcon from "@mui/icons-material/Visibility";
import GroupAddIcon from "@mui/icons-material/GroupAdd";
import DeleteIcon from "@mui/icons-material/Delete";
import MoreHorizIcon from "@mui/icons-material/MoreHoriz";
import FolderSharedIcon from "@mui/icons-material/FolderShared";
import { useMsal } from "@azure/msal-react";

import {
    get_data_group_by_team,
    getDataGroupContents,
    create_data_group,
    edit_data_group,
    delete_data_group,
    updateDataGroupPublication,
    get_users_by_team_id,
    DataGroupDisplay,
    DataGroupContentItem,
    TeamProfile,
    User
} from "../../../api";

import { getToken } from "../../../authConfig";
import { useNotification } from "../../../utill/NotificationProvider";

type PublicationStatus = "not_applicable" | "draft" | "published" | "retired";

type PublicationChange = {
    group: DataGroupDisplay;
    exposure: "internal" | "external";
    status: PublicationStatus;
};

/* =========================================================
   PAGE
========================================================= */
export function DataGroupManagementPage({ team, canManageExternalChannels = false }: { team: TeamProfile | null; canManageExternalChannels?: boolean }) {
    const { instance } = useMsal();
    const [dataGroups, setDataGroups] = useState<DataGroupDisplay[]>([]);
    const [users, setUsers] = useState<User[]>([]);
    const [search, setSearch] = useState("");
    const [loading, setLoading] = useState(false);
    const [saving, setSaving] = useState(false);
    const [deletingId, setDeletingId] = useState<string | null>(null);
    const [openNew, setOpenNew] = useState(false);
    const [viewGroup, setViewGroup] = useState<DataGroupDisplay | null>(null);
    const [viewContents, setViewContents] = useState<DataGroupContentItem[]>([]);
    const [viewContentsLoading, setViewContentsLoading] = useState(false);
    const [viewContentsError, setViewContentsError] = useState("");
    const [assignGroup, setAssignGroup] = useState<DataGroupDisplay | null>(null);
    const [deleteGroup, setDeleteGroup] = useState<DataGroupDisplay | null>(null);
    const [publicationChange, setPublicationChange] = useState<PublicationChange | null>(null);
    const [actionAnchor, setActionAnchor] = useState<HTMLElement | null>(null);
    const [actionGroup, setActionGroup] = useState<DataGroupDisplay | null>(null);
    const [usersLoading, setUsersLoading] = useState(false);
    const { showNotification } = useNotification();
    /* =========================
       LOAD DATA GROUP BY TEAM
    ========================= */
    useEffect(() => {
        const loadDataGroups = async () => {
            if (!team?._id) return;

            try {
                setLoading(true);
                const token = await getToken(instance);
                if (!token) return;

                const result = await get_data_group_by_team(team._id, token);
                setDataGroups(result ?? []);
            } catch (err) {
                console.error("load data group failed:", err);
                showNotification(err instanceof Error ? err.message : "Failed to load data groups", "error");
            } finally {
                setLoading(false);
            }
        };

        loadDataGroups();
    }, [team, instance]);

    useEffect(() => {
        let active = true;
        const loadContents = async () => {
            if (!viewGroup || !team?._id) {
                setViewContents([]);
                setViewContentsError("");
                return;
            }
            try {
                setViewContentsLoading(true);
                setViewContentsError("");
                const token = await getToken(instance);
                if (!token) return;
                const contents = await getDataGroupContents(team._id, viewGroup._id, token);
                if (active) setViewContents(contents);
            } catch (err) {
                if (active) {
                    setViewContents([]);
                    setViewContentsError(err instanceof Error ? err.message : "Failed to load knowledge contents");
                }
            } finally {
                if (active) setViewContentsLoading(false);
            }
        };
        void loadContents();
        return () => {
            active = false;
        };
    }, [viewGroup, team, instance]);

    /* =========================
       LOAD USERS FOR ASSIGN USER
       👉 Users มาจาก API get_users_by_team_id
       👉 Response: { users: User[] }
    ========================= */
    useEffect(() => {
        const loadUsers = async () => {
            if (!team?._id) return;

            try {
                setUsersLoading(true);
                const token = await getToken(instance);
                if (!token) return;

                const result = await get_users_by_team_id(team._id, token);

                // ✅ สำคัญ: API response เป็น { users: [] }
                setUsers(result?.users ?? []);
            } catch (err) {
                console.error("load users failed:", err);
                showNotification(err instanceof Error ? err.message : "Failed to load team members", "error");
            } finally {
                setUsersLoading(false);
            }
        };

        loadUsers();
    }, [team, instance]);


    const changePublication = async (
        group: DataGroupDisplay,
        exposure: "internal" | "external",
        status: PublicationStatus
    ) => {
        if (!team?._id) return;
        try {
            setSaving(true);
            const token = await getToken(instance);
            if (!token) return;
            await updateDataGroupPublication(team._id, group._id, exposure, status, token);
            const refreshed = await get_data_group_by_team(team._id, token);
            setDataGroups(refreshed ?? []);
            showNotification(`External publication updated: ${status}`, "success");
        } catch (err) {
            showNotification(err instanceof Error ? err.message : "Failed to update external publication", "error");
        } finally {
            setSaving(false);
            setPublicationChange(null);
            setActionAnchor(null);
            setActionGroup(null);
        }
    };

    const requestPublicationChange = (change: PublicationChange) => {
        setPublicationChange(change);
        setActionAnchor(null);
        setActionGroup(null);
    };

    const filteredGroups = useMemo(() => {
        const query = search.trim().toLowerCase();
        if (!query) return dataGroups;
        return dataGroups.filter(d =>
            [d.name, d.description].filter(Boolean).some(value => String(value).toLowerCase().includes(query))
        );
    }, [dataGroups, search]);

    /* =========================
       RENDER
    ========================= */
    return (
        <Stack spacing={2}>
            {/* HEADER */}
            <Box display="flex" justifyContent="space-between" alignItems="center">
                <Box>
                    <Typography variant="h6">Data Group Management</Typography>
                    <Typography variant="body2" color="text.secondary">
                        Describe, organize, and control access to Team Knowledge
                    </Typography>
                </Box>

                <Button variant="contained" startIcon={<AddIcon />} onClick={() => setOpenNew(true)} disabled={!team}>
                    New Data Group
                </Button>
            </Box>

            <TextField size="small" placeholder="Search data group..." value={search} onChange={e => setSearch(e.target.value)} sx={{ maxWidth: 300 }} />

            <Divider />

            {/* CARD GRID */}
            <Box sx={{ maxHeight: 560, overflowY: "auto", pr: 0.5 }}>
                {loading ? (
                    <DataGroupListSkeleton count={6} />
                ) : filteredGroups.length === 0 ? (
                    <Typography color="text.secondary">No data group found</Typography>
                ) : (
                    <Box sx={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(min(100%, 240px), 1fr))", gap: 2, p: 0.25 }}>
                        {filteredGroups.map(dg => (
                            <Paper
                                key={dg._id}
                                variant="outlined"
                                role="button"
                                tabIndex={0}
                                onClick={() => setViewGroup(dg)}
                                onKeyDown={event => {
                                    if (event.key === "Enter" || event.key === " ") {
                                        event.preventDefault();
                                        setViewGroup(dg);
                                    }
                                }}
                                sx={{
                                    p: 2,
                                    minHeight: 300,
                                    display: "flex",
                                    flexDirection: "column",
                                    alignItems: "center",
                                    textAlign: "center",
                                    position: "relative",
                                    cursor: "pointer",
                                    transition: "transform 150ms ease, box-shadow 150ms ease, border-color 150ms ease",
                                    "&:hover": { transform: "translateY(-2px)", boxShadow: 3, borderColor: "primary.light" },
                                    "&:focus-visible": { outline: "3px solid", outlineColor: "primary.light", outlineOffset: 2 }
                                }}
                            >
                                <Chip size="small" color={dg.access_mode === "team" ? "success" : "default"} label={dg.access_mode === "team" ? "Entire team" : "Selected users"} sx={{ position: "absolute", top: 12, left: 12 }} />
                                <IconButton size="small" aria-label={`Actions for ${dg.name}`} onClick={event => { event.stopPropagation(); setActionGroup(dg); setActionAnchor(event.currentTarget); }} sx={{ position: "absolute", top: 8, right: 8 }}>
                                    <MoreHorizIcon />
                                </IconButton>
                                <Avatar variant="rounded" sx={{ width: 72, height: 72, mt: 3, mb: 2, bgcolor: "info.main", boxShadow: 1 }}>
                                    <FolderSharedIcon sx={{ fontSize: 40 }} />
                                </Avatar>
                                <Typography variant="h6" fontSize="1rem" fontWeight={700} sx={{ minHeight: 42, overflowWrap: "anywhere" }}>{dg.name}</Typography>
                                <Typography
                                    variant="body2"
                                    color="text.secondary"
                                    sx={{
                                        minHeight: 40,
                                        display: "-webkit-box",
                                        WebkitLineClamp: 2,
                                        WebkitBoxOrient: "vertical",
                                        overflow: "hidden",
                                        fontStyle: dg.description ? "normal" : "italic"
                                    }}
                                >
                                    {dg.description || "No description yet"}
                                </Typography>
                                {dg.exposure === "external" && (
                                    <Chip size="small" color={dg.publication_status === "published" ? "primary" : "warning"} label={`External · ${dg.publication_status || "draft"}`} sx={{ mt: 1 }} />
                                )}
                                <Box sx={{ flex: 1 }} />
                                <Stack direction="row" spacing={1} useFlexGap flexWrap="wrap" justifyContent="center" sx={{ mt: 2 }}>
                                    <Chip size="small" variant="outlined" label={`${dg.content_count ?? 0} sources`} />
                                    {dg.access_mode === "selected_users" && (
                                        <Chip size="small" variant="outlined" label={`${dg.user_id?.length ?? 0} users`} />
                                    )}
                                </Stack>
                            </Paper>
                        ))}
                    </Box>
                )}
            </Box>

            <Menu anchorEl={actionAnchor} open={Boolean(actionAnchor)} onClose={() => { setActionAnchor(null); setActionGroup(null); }}>
                <MenuItem onClick={() => { if (actionGroup) setViewGroup(actionGroup); setActionAnchor(null); setActionGroup(null); }}>
                    <VisibilityIcon fontSize="small" sx={{ mr: 1.5 }} /> View details
                </MenuItem>
                <MenuItem onClick={() => { if (actionGroup) setAssignGroup(actionGroup); setActionAnchor(null); setActionGroup(null); }}>
                    <GroupAddIcon fontSize="small" sx={{ mr: 1.5 }} /> Edit details and access
                </MenuItem>
                {actionGroup?.access_mode === "team" && actionGroup.exposure !== "external" && (
                    <MenuItem disabled={saving} onClick={() => requestPublicationChange({ group: actionGroup, exposure: "external", status: "draft" })}>
                        Prepare external draft
                    </MenuItem>
                )}
                {canManageExternalChannels && actionGroup?.access_mode === "team" && actionGroup.exposure === "external" && actionGroup.publication_status !== "published" && (
                    <MenuItem disabled={saving} onClick={() => requestPublicationChange({ group: actionGroup, exposure: "external", status: "published" })}>
                        Publish for external customers
                    </MenuItem>
                )}
                {canManageExternalChannels && actionGroup?.publication_status === "published" && (
                    <MenuItem disabled={saving} onClick={() => requestPublicationChange({ group: actionGroup, exposure: "external", status: "retired" })}>
                        Retire external publication
                    </MenuItem>
                )}
                <MenuItem disabled={!actionGroup || deletingId === actionGroup._id} onClick={() => { if (actionGroup) setDeleteGroup(actionGroup); setActionAnchor(null); setActionGroup(null); }} sx={{ color: "error.main" }}>
                    <DeleteIcon fontSize="small" sx={{ mr: 1.5 }} /> Delete
                </MenuItem>
            </Menu>

            {/* CREATE */}
            <NewDataGroupDialog
                open={openNew}
                loading={saving}
                users={users}
                usersLoading={usersLoading}
                onClose={() => setOpenNew(false)}
                onCreate={async payload => {
                    if (!team?._id) return;

                    try {
                        setSaving(true);
                        const token = await getToken(instance);
                        if (!token) return;

                        await create_data_group(team._id, payload.name, payload.description, payload.users_id, payload.access_mode, token);

                        const refreshed = await get_data_group_by_team(team._id, token);
                        setDataGroups(refreshed ?? []);
                        setOpenNew(false);
                        showNotification("Data group created successfully", "success");
                    } catch (err) {
                        console.error("create data group failed:", err);
                        showNotification(err instanceof Error ? err.message : "Failed to create data group", "error");
                    } finally {
                        setSaving(false);
                    }
                }}
            />

            {/* VIEW */}
            <ViewDataGroupDialog
                group={viewGroup}
                contents={viewContents}
                contentsLoading={viewContentsLoading}
                contentsError={viewContentsError}
                onClose={() => setViewGroup(null)}
            />

            {/* ASSIGN USERS + EDIT NAME */}
            <AssignUserDialog
                group={assignGroup}
                users={users}
                loading={saving}
                usersLoading={usersLoading}
                onCancel={() => setAssignGroup(null)}
                onConfirm={async (payload: DataGroupFormPayload) => {
                    if (!assignGroup || !team?._id) return;

                    try {
                        setSaving(true);
                        const token = await getToken(instance);
                        if (!token) return;

                        const dataGroupId = assignGroup._id;
                        await edit_data_group(dataGroupId, payload.name, payload.description, payload.users_id, payload.access_mode, token);

                        const refreshed = await get_data_group_by_team(team._id, token);
                        setDataGroups(refreshed ?? []);
                        setAssignGroup(null);
                        showNotification("Data group updated successfully", "success");
                    } catch (err) {
                        console.error("edit data group failed:", err);
                        showNotification(err instanceof Error ? err.message : "Failed to update data group", "error");
                    } finally {
                        setSaving(false);
                    }
                }}
            />

            <PublicationConfirmationDialog
                change={publicationChange}
                loading={saving}
                onCancel={() => setPublicationChange(null)}
                onConfirm={async () => {
                    if (!publicationChange) return;
                    await changePublication(publicationChange.group, publicationChange.exposure, publicationChange.status);
                }}
            />

            {/* DELETE */}
            <DeleteDataGroupDialog
                group={deleteGroup}
                loading={deletingId === deleteGroup?._id}
                onCancel={() => setDeleteGroup(null)}
                onConfirm={async () => {
                    if (!deleteGroup || !team?._id) return;

                    try {
                        setDeletingId(deleteGroup._id);

                        const token = await getToken(instance);
                        if (!token) return;

                        await delete_data_group(team._id, deleteGroup._id, token);

                        setDataGroups(prev => prev.filter(d => d._id !== deleteGroup._id));
                        setDeleteGroup(null);
                        showNotification("Data group deleted successfully", "success");
                    } catch (err) {
                        console.error("delete data group failed:", err);
                        showNotification("Failed to delete data group", "error");
                    } finally {
                        setDeletingId(null);
                    }
                }}
            />
        </Stack>
    );
}

/* =========================================================
   DIALOG COMPONENTS
========================================================= */

type DataGroupAccessMode = "team" | "selected_users";

type DataGroupFormPayload = {
    name: string;
    description: string;
    access_mode: DataGroupAccessMode;
    users_id: string[];
};

function userIdentity(user: User): string {
    const email = user.email || user.ad_email || "No email";
    return user.employee_id ? `${email} · Employee ID: ${user.employee_id}` : email;
}

function DataGroupAccessEditor({
    accessMode,
    onAccessModeChange,
    selectedIds,
    onSelectedIdsChange,
    users,
    usersLoading,
    disabled
}: {
    accessMode: DataGroupAccessMode;
    onAccessModeChange: (mode: DataGroupAccessMode) => void;
    selectedIds: string[];
    onSelectedIdsChange: (ids: string[]) => void;
    users: User[];
    usersLoading: boolean;
    disabled: boolean;
}) {
    const [userSearch, setUserSearch] = useState("");
    const filteredUsers = useMemo(() => {
        const query = userSearch.trim().toLowerCase();
        if (!query) return users;
        return users.filter(user =>
            [user.first_name, user.last_name, user.email, user.ad_email, user.employee_id]
                .filter(Boolean)
                .some(value => String(value).toLowerCase().includes(query))
        );
    }, [userSearch, users]);

    return (
        <Stack spacing={2} mt={2}>
            <Divider />
            <FormControl disabled={disabled}>
                <FormLabel>Who can use this data group?</FormLabel>
                <RadioGroup value={accessMode} onChange={event => onAccessModeChange(event.target.value as DataGroupAccessMode)}>
                    <FormControlLabel value="team" control={<Radio />} label="Entire team" />
                    <FormControlLabel value="selected_users" control={<Radio />} label="Selected users only" />
                </RadioGroup>
            </FormControl>

            {accessMode === "team" ? (
                <Alert severity="info">All current and future members of this team can retrieve documents assigned to this data group.</Alert>
            ) : (
                <>
                    <Alert severity={selectedIds.length > 0 ? "info" : "warning"}>
                        {selectedIds.length > 0 ? `${selectedIds.length} user(s) selected.` : "Select at least one team member."}
                    </Alert>
                    <TextField
                        size="small"
                        fullWidth
                        placeholder="Search by name, email, or employee ID..."
                        value={userSearch}
                        disabled={disabled}
                        onChange={event => setUserSearch(event.target.value)}
                    />
                    <Typography variant="caption" color="text.secondary">
                        Showing {filteredUsers.length} of {users.length} team members
                    </Typography>
                    <Box sx={{ maxHeight: 300, overflowY: "auto", border: "1px solid", borderColor: "divider", borderRadius: 1, px: 1 }}>
                        {usersLoading ? (
                            <UserListSkeleton count={8} />
                        ) : filteredUsers.length === 0 ? (
                            <Typography color="text.secondary" sx={{ p: 2 }}>
                                No matching team members
                            </Typography>
                        ) : (
                            filteredUsers.map(user => (
                                <Box key={user._id} display="flex" alignItems="center" py={0.5}>
                                    <Checkbox
                                        disabled={disabled}
                                        checked={selectedIds.includes(user._id)}
                                        onChange={() =>
                                            onSelectedIdsChange(
                                                selectedIds.includes(user._id)
                                                    ? selectedIds.filter(id => id !== user._id)
                                                    : [...selectedIds, user._id]
                                            )
                                        }
                                    />
                                    <Box minWidth={0}>
                                        <Typography noWrap>
                                            {user.first_name} {user.last_name}
                                        </Typography>
                                        <Typography variant="caption" color="text.secondary" noWrap>
                                            {userIdentity(user)}
                                        </Typography>
                                    </Box>
                                </Box>
                            ))
                        )}
                    </Box>
                </>
            )}
        </Stack>
    );
}

function NewDataGroupDialog({
    open,
    loading,
    users,
    usersLoading,
    onClose,
    onCreate
}: {
    open: boolean;
    loading: boolean;
    users: User[];
    usersLoading: boolean;
    onClose: () => void;
    onCreate: (payload: DataGroupFormPayload) => Promise<void>;
}) {
    const [name, setName] = useState("");
    const [description, setDescription] = useState("");
    const [accessMode, setAccessMode] = useState<DataGroupAccessMode>("team");
    const [selectedIds, setSelectedIds] = useState<string[]>([]);

    useEffect(() => {
        if (!open) {
            setName("");
            setDescription("");
            setAccessMode("team");
            setSelectedIds([]);
        }
    }, [open]);

    return (
        <Dialog open={open} onClose={loading ? undefined : onClose} maxWidth="sm" fullWidth>
            <DialogTitle>New Data Group</DialogTitle>
            <DialogContent dividers>
                <TextField label="Data Group Name" fullWidth disabled={loading} value={name} onChange={e => setName(e.target.value)} />
                <TextField
                    label="Description"
                    fullWidth
                    multiline
                    minRows={3}
                    disabled={loading}
                    value={description}
                    onChange={event => setDescription(event.target.value.slice(0, 500))}
                    helperText={`${description.length}/500 · Describe what belongs in this data group.`}
                    sx={{ mt: 2 }}
                />
                <DataGroupAccessEditor
                    accessMode={accessMode}
                    onAccessModeChange={setAccessMode}
                    selectedIds={selectedIds}
                    onSelectedIdsChange={setSelectedIds}
                    users={users}
                    usersLoading={usersLoading}
                    disabled={loading}
                />
            </DialogContent>
            <DialogActions>
                <Button onClick={onClose} disabled={loading}>
                    Cancel
                </Button>
                <Button
                    variant="contained"
                    disabled={!name.trim() || loading || (accessMode === "selected_users" && selectedIds.length === 0)}
                    onClick={() => onCreate({ name: name.trim(), description: description.trim(), access_mode: accessMode, users_id: accessMode === "team" ? [] : selectedIds })}
                >
                    {loading ? "Creating..." : "Create"}
                </Button>
            </DialogActions>
        </Dialog>
    );
}

function VirtualizedDataGroupList({
    items,
    height = 400,
    itemHeight = 88,
    overscan = 5,
    renderItem
}: {
    items: any[];
    height?: number;
    itemHeight?: number;
    overscan?: number;
    renderItem: (item: any) => React.ReactNode;
}) {
    const [scrollTop, setScrollTop] = useState(0);

    const totalHeight = items.length * itemHeight;

    const startIndex = Math.max(0, Math.floor(scrollTop / itemHeight) - overscan);
    const endIndex = Math.min(items.length - 1, Math.floor((scrollTop + height) / itemHeight) + overscan);

    const visibleItems = items.slice(startIndex, endIndex + 1);

    const offsetY = startIndex * itemHeight;

    return (
        <Box sx={{ height, overflowY: "auto", position: "relative" }} onScroll={e => setScrollTop((e.target as HTMLDivElement).scrollTop)}>
            {/* spacer to create scroll height */}
            <Box sx={{ height: totalHeight, position: "relative" }}>
                {/* visible window */}
                <Box sx={{ position: "absolute", top: offsetY, left: 0, right: 0 }}>
                    {visibleItems.map((item, idx) => (
                        <Box key={item._id ?? `${startIndex}-${idx}`} sx={{ height: itemHeight, display: "flex", alignItems: "stretch" }}>
                            {renderItem(item)}
                        </Box>
                    ))}
                </Box>
            </Box>
        </Box>
    );
}

function formatContentSize(size: number): string {
    if (!size) return "—";
    const units = ["B", "KB", "MB", "GB"];
    let value = size;
    let index = 0;
    while (value >= 1024 && index < units.length - 1) {
        value /= 1024;
        index += 1;
    }
    return `${value.toFixed(index === 0 ? 0 : 1)} ${units[index]}`;
}

function formatContentDate(value?: string | null): string {
    if (!value) return "Not indexed";
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? "Not indexed" : date.toLocaleString();
}

function ViewDataGroupDialog({
    group,
    contents,
    contentsLoading,
    contentsError,
    onClose
}: {
    group: DataGroupDisplay | null;
    contents: DataGroupContentItem[];
    contentsLoading: boolean;
    contentsError: string;
    onClose: () => void;
}) {
    const [contentSearch, setContentSearch] = useState("");
    useEffect(() => setContentSearch(""), [group?._id]);
    const filteredContents = useMemo(() => {
        const query = contentSearch.trim().toLowerCase();
        return query ? contents.filter(item => item.name.toLowerCase().includes(query)) : contents;
    }, [contents, contentSearch]);
    if (!group) return null;

    return (
        <Dialog open onClose={onClose} maxWidth="md" fullWidth>
            <DialogTitle>{group.name}</DialogTitle>
            <DialogContent dividers>
                <Stack spacing={3}>
                    <Box>
                        <Typography variant="overline" color="text.secondary">Description</Typography>
                        <Typography sx={{ whiteSpace: "pre-wrap" }}>
                            {group.description || "No description has been added."}
                        </Typography>
                    </Box>

                    <Box>
                        <Typography variant="overline" color="text.secondary">Access</Typography>
                        {group.access_mode === "team" ? (
                            <Alert severity="success">Everyone in this team can use this data group.</Alert>
                        ) : (
                            <Stack spacing={1}>
                                <Typography variant="subtitle2">Selected users ({group.user_id?.length ?? 0})</Typography>
                                {group.user_id.map((u: User) => (
                                    <Box key={u._id}>
                                        <Typography>{u.first_name} {u.last_name}</Typography>
                                        <Typography variant="caption" color="text.secondary">{userIdentity(u)}</Typography>
                                    </Box>
                                ))}
                            </Stack>
                        )}
                    </Box>

                    <Box>
                        <Box display="flex" justifyContent="space-between" alignItems="center" gap={2} mb={1.5}>
                            <Box>
                                <Typography variant="h6" fontSize="1rem">Knowledge contents</Typography>
                                <Typography variant="body2" color="text.secondary">
                                    Current documents and websites assigned to this data group
                                </Typography>
                            </Box>
                            <Chip size="small" label={`${contents.length} sources`} />
                        </Box>
                        <TextField
                            size="small"
                            fullWidth
                            placeholder="Search knowledge contents..."
                            value={contentSearch}
                            onChange={event => setContentSearch(event.target.value)}
                            sx={{ mb: 1.5 }}
                        />
                        {contentsError ? (
                            <Alert severity="error">{contentsError}</Alert>
                        ) : contentsLoading ? (
                            <Stack spacing={1}>
                                {Array.from({ length: 3 }).map((_, index) => (
                                    <Skeleton key={index} variant="rounded" height={72} />
                                ))}
                            </Stack>
                        ) : filteredContents.length === 0 ? (
                            <Paper variant="outlined" sx={{ p: 3, textAlign: "center" }}>
                                <Typography color="text.secondary">
                                    {contents.length === 0 ? "No knowledge sources are assigned yet." : "No matching source found."}
                                </Typography>
                            </Paper>
                        ) : (
                            <Stack spacing={1} sx={{ maxHeight: 320, overflowY: "auto", pr: 0.5 }}>
                                {filteredContents.map(item => (
                                    <Paper key={item.id} variant="outlined" sx={{ p: 1.5 }}>
                                        <Box display="flex" justifyContent="space-between" alignItems="flex-start" gap={2}>
                                            <Box minWidth={0}>
                                                <Typography fontWeight={600} sx={{ overflowWrap: "anywhere" }}>{item.name}</Typography>
                                                <Typography variant="caption" color="text.secondary">
                                                    {item.source_type === "website" ? `Website · ${item.pages ?? 0} pages` : "Document"}
                                                    {` · ${formatContentSize(item.size)} · Indexed ${formatContentDate(item.indexed_at)}`}
                                                </Typography>
                                            </Box>
                                            <Chip
                                                size="small"
                                                color={item.status === "ready" ? "success" : item.status === "failed" ? "error" : item.status === "processing" ? "info" : "warning"}
                                                label={item.status === "ready" ? "Ready" : item.status === "failed" ? "Failed" : item.status === "processing" ? "Processing" : "Duplicate"}
                                            />
                                        </Box>
                                    </Paper>
                                ))}
                            </Stack>
                        )}
                    </Box>
                </Stack>
            </DialogContent>
            <DialogActions>
                <Button onClick={onClose}>Close</Button>
            </DialogActions>
        </Dialog>
    );
}

function UserListSkeleton({ count = 8 }: { count?: number }) {
    return (
        <Box sx={{ px: 1 }}>
            {Array.from({ length: count }).map((_, idx) => (
                <Box key={idx} display="flex" alignItems="center" py={0.75}>
                    <Skeleton variant="rectangular" width={22} height={22} sx={{ borderRadius: 0.5, mr: 2 }} />
                    <Box sx={{ width: "100%" }}>
                        <Skeleton variant="text" width="40%" height={22} />
                        <Skeleton variant="text" width="55%" height={18} />
                    </Box>
                </Box>
            ))}
        </Box>
    );
}

function AssignUserDialog({
    group,
    users,
    loading,
    usersLoading,
    onCancel,
    onConfirm
}: {
    group: DataGroupDisplay | null;
    users: User[];
    loading: boolean;
    usersLoading: boolean;
    onCancel: () => void;
    onConfirm: (payload: DataGroupFormPayload) => Promise<void>;
}) {
    const [name, setName] = useState("");
    const [description, setDescription] = useState("");
    const [selectedIds, setSelectedIds] = useState<string[]>([]);
    const [accessMode, setAccessMode] = useState<DataGroupAccessMode>("team");

    useEffect(() => {
        if (!group) return;
        setName(group.name);
        setDescription(group.description ?? "");
        setSelectedIds(group.user_id.map(u => u._id));
        setAccessMode(group.access_mode ?? (group.user_id.length === 0 ? "team" : "selected_users"));
    }, [group]);

    const originalIds = useMemo(() => (group?.user_id ?? []).map(u => u._id).sort(), [group]);

    const hasUserChange = JSON.stringify([...selectedIds].sort()) !== JSON.stringify(originalIds);
    const originalAccessMode = group?.access_mode ?? ((group?.user_id.length ?? 0) === 0 ? "team" : "selected_users");
    const hasNameChange = name.trim() !== (group?.name ?? "").trim();
    const hasDescriptionChange = description.trim() !== (group?.description ?? "").trim();
    const hasChange = hasUserChange || hasNameChange || hasDescriptionChange || accessMode !== originalAccessMode;

    const isDisabled = loading;

    if (!group) return null;

    return (
        <Dialog open onClose={loading ? undefined : onCancel} maxWidth="sm" fullWidth>
            <DialogTitle>Edit Data Group – {group.name}</DialogTitle>

            <DialogContent dividers>
                {/* EDIT NAME */}
                <Box mb={2}>
                    <TextField label="Data Group Name" fullWidth disabled={isDisabled} value={name} onChange={e => setName(e.target.value)} />
                    <TextField
                        label="Description"
                        fullWidth
                        multiline
                        minRows={3}
                        disabled={isDisabled}
                        value={description}
                        onChange={event => setDescription(event.target.value.slice(0, 500))}
                        helperText={`${description.length}/500 · Describe what belongs in this data group.`}
                        sx={{ mt: 2 }}
                    />
                </Box>

                <DataGroupAccessEditor
                    accessMode={accessMode}
                    onAccessModeChange={setAccessMode}
                    selectedIds={selectedIds}
                    onSelectedIdsChange={setSelectedIds}
                    users={users}
                    usersLoading={usersLoading}
                    disabled={isDisabled}
                />
            </DialogContent>

            <DialogActions>
                <Button onClick={onCancel} disabled={isDisabled}>
                    Cancel
                </Button>

                <Button
                    variant="contained"
                    disabled={!hasChange || isDisabled || !name.trim() || (accessMode === "selected_users" && selectedIds.length === 0)}
                    onClick={() => onConfirm({ name: name.trim(), description: description.trim(), access_mode: accessMode, users_id: accessMode === "team" ? [] : selectedIds })}
                >
                    {loading ? "Saving..." : "Save"}
                </Button>
            </DialogActions>
        </Dialog>
    );
}

function PublicationConfirmationDialog({
    change,
    loading,
    onCancel,
    onConfirm
}: {
    change: PublicationChange | null;
    loading: boolean;
    onCancel: () => void;
    onConfirm: () => Promise<void>;
}) {
    if (!change) return null;

    const content =
        change.status === "published"
            ? {
                  title: "Publish for External Customers",
                  action: "Publish",
                  severity: "warning" as const,
                  message: "This data group will become available immediately to External Customer API keys that include it."
              }
            : change.status === "retired"
              ? {
                    title: "Retire External Publication",
                    action: "Retire",
                    severity: "warning" as const,
                    message: "Existing External Customer API keys will lose access immediately. Internal knowledge is not deleted."
                }
              : {
                    title: "Prepare External Draft",
                    action: "Prepare Draft",
                    severity: "info" as const,
                    message: "This marks the data group for external review. It remains unavailable to customers until published."
                };

    return (
        <Dialog open onClose={loading ? undefined : onCancel} maxWidth="xs" fullWidth>
            <DialogTitle>{content.title}</DialogTitle>
            <DialogContent dividers>
                <Stack spacing={2}>
                    <Typography>
                        Data Group: <strong>{change.group.name}</strong>
                    </Typography>
                    <Alert severity={content.severity}>{content.message}</Alert>
                </Stack>
            </DialogContent>
            <DialogActions>
                <Button onClick={onCancel} disabled={loading}>Cancel</Button>
                <Button
                    color={change.status === "retired" ? "error" : "primary"}
                    variant="contained"
                    disabled={loading}
                    onClick={() => void onConfirm()}
                >
                    {loading ? "Saving..." : content.action}
                </Button>
            </DialogActions>
        </Dialog>
    );
}

function DataGroupListSkeleton({ count = 6 }: { count?: number }) {
    return (
        <Box sx={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(min(100%, 240px), 1fr))", gap: 2, p: 0.25 }}>
            {Array.from({ length: count }).map((_, idx) => (
                <Paper
                    key={idx}
                    variant="outlined"
                    sx={{ p: 2, minHeight: 300, display: "flex", flexDirection: "column", alignItems: "center" }}
                >
                    <Skeleton variant="rounded" width={72} height={72} sx={{ mt: 3, mb: 2 }} />
                    <Skeleton variant="text" width="65%" height={28} />
                    <Skeleton variant="text" width="85%" />
                    <Box sx={{ flex: 1 }} />
                    <Skeleton variant="rounded" width={120} height={24} />
                </Paper>
            ))}
        </Box>
    );
}

function DeleteDataGroupDialog({
    group,
    loading,
    onCancel,
    onConfirm
}: {
    group: DataGroupDisplay | null;
    loading: boolean;
    onCancel: () => void;
    onConfirm: () => Promise<void>;
}) {
    if (!group) return null;

    return (
        <Dialog open onClose={loading ? undefined : onCancel} maxWidth="xs" fullWidth>
            <DialogTitle>Delete Data Group</DialogTitle>
            <DialogContent>
                <Typography>
                    Delete <strong>{group.name}</strong> ?
                </Typography>
            </DialogContent>
            <DialogActions>
                <Button onClick={onCancel} disabled={loading}>
                    Cancel
                </Button>
                <Button color="error" variant="contained" disabled={loading} onClick={onConfirm}>
                    {loading ? "Deleting..." : "Delete"}
                </Button>
            </DialogActions>
        </Dialog>
    );
}
