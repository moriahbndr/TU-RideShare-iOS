const express = require("express");
const { createHash } = require("crypto");

const LOG_BUFFER_LIMIT = 400;
const logBuffer = [];

const serializeLogPart = (part) => {
  if (typeof part === "string") {
    return part;
  }
  try {
    return JSON.stringify(part);
  } catch (_err) {
    return String(part);
  }
};

const recordLog = (...parts) => {
  const message = parts.map(serializeLogPart).join(" ");
  logBuffer.push({ timestamp: new Date().toISOString(), message });
  if (logBuffer.length > LOG_BUFFER_LIMIT) {
    logBuffer.shift();
  }
  console.log(message);
};

/**
 * Represents a user within TURServer
 * @typedef {Object} User
 * @property {number} id
 * @property {string} fName
 * @property {string} lName
 * @property {string} tuId
 * @property {string} password
 * @property {boolean} isSharing
 * @property {{ latitude: number, longitude: number }} location
 * @property {boolean} verified
 * @property {string | null} [profileImage]
 */

const app = express();
app.use(express.json());

app.use((req, _res, next) => {
  if (req.headers["x-tur-auto-refresh"] !== "1") {
    const timestamp = new Date().toISOString();
    recordLog(`[${timestamp}] ${req.method} ${req.originalUrl}`);
  }
  next();
});

/** @type {Map<number, User>} */
const seedUsers = () => [
  [
    1,
    {
      id: 1,
      fName: "Ada",
      lName: "Lovelace",
      tuId: "0766253",
      password: "ada12345",
      isSharing: true,
      location: { latitude: 51.5007, longitude: -0.1246 },
      verified: true,
      profileImage: "https://example.com/avatars/ada.png",
    },
  ],
  [
    2,
    {
      id: 2,
      fName: "Alan",
      lName: "Turing",
      tuId: "0824491",
      password: "alan12345",
      isSharing: false,
      location: { latitude: 52.2053, longitude: 0.1218 },
      verified: false,
      profileImage: null,
    },
  ],
];

/** @type {Map<number, User>} */
const users = new Map(seedUsers());

/** @typedef {{
 *   tuId: string,
 *   imageUrl?: string | null,
 *   status: "pending" | "approved" | "rejected",
 *   submittedAt: string,
 *   completedAt?: string
 * }} ValidationRequest
 */

/** @type {Map<string, ValidationRequest>} */
const seedValidations = () => [
  [
    "0766253",
    {
      tuId: "0766253",
      imageUrl: "https://example.com/uploads/ada-id.png",
      status: "approved",
      submittedAt: new Date(Date.now() - 1000 * 60 * 60 * 5).toISOString(),
      completedAt: new Date(Date.now() - 1000 * 60 * 60 * 4).toISOString(),
    },
  ],
  [
    "0824491",
    {
      tuId: "0824491",
      imageUrl: null,
      status: "pending",
      submittedAt: new Date(Date.now() - 1000 * 60 * 10).toISOString(),
    },
  ],
];

/** @type {Map<string, ValidationRequest>} */
const validations = new Map(seedValidations());

const resetState = () => {
  users.clear();
  seedUsers().forEach(([id, user]) => users.set(id, user));
  validations.clear();
  seedValidations().forEach(([key, record]) => validations.set(key, record));
};

const computeNextUserId = () => {
  if (users.size === 0) {
    return 1;
  }
  return (
    Math.max(
      ...Array.from(users.values()).map((user) => Number(user.id) || 0)
    ) + 1
  );
};

const getUser = (id) => {
  const parsedId = Number(id);
  if (Number.isNaN(parsedId)) {
    return { error: `Invalid id '${id}'. Id must be a number.` };
  }

  const user = users.get(parsedId);
  if (!user) {
    return { error: `User with id '${parsedId}' not found.` };
  }

  return { user };
};

const getUserByTuId = (tuId) => {
  const user = Array.from(users.values()).find((entry) => entry.tuId === tuId);
  if (!user) {
    return { error: `User with tuId '${tuId}' not found.` };
  }

  return { user };
};

const createValidationRecord = (tuId, imageUrl) => {
  return {
    tuId,
    imageUrl: imageUrl ? String(imageUrl) : null,
    status: "pending",
    submittedAt: new Date().toISOString(),
  };
};

const hashSecret = (value) => {
  return createHash("sha256").update(String(value || "")).digest("hex");
};

const logLoginAttempt = (tuId, password, status) => {
  const timestamp = new Date().toISOString();
  const pwdHash = hashSecret(password);
  recordLog(
    `[${timestamp}] LOGIN ${status} tuId=${tuId || "<missing>"} passwordHash=${pwdHash}`
  );
};

app.get("/users", (req, res) => {
  let result = Array.from(users.values());
  if (typeof req.query.verified !== "undefined") {
    const shouldBeVerified = req.query.verified === "true";
    result = result.filter((user) => user.verified === shouldBeVerified);
  }

  if (typeof req.query.isSharing !== "undefined") {
    const shouldBeSharing = req.query.isSharing === "true";
    result = result.filter((user) => user.isSharing === shouldBeSharing);
  }

  return res.json(result);
});

app.get("/users/next-id", (_req, res) => {
  return res.json({ nextId: computeNextUserId() });
});

app.get("/users/:id", (req, res) => {
  const { error, user } = getUser(req.params.id);
  if (error) {
    return res.status(404).json({ error });
  }

  return res.json(user);
});

app.post("/users", (req, res) => {
  const body = req.body || {};
  const rawId =
    typeof body.id === "number" && !Number.isNaN(body.id)
      ? body.id
      : Number(body.id);
  const id = Number.isFinite(rawId) && rawId > 0 ? rawId : computeNextUserId();

  const requiredFields = {
    tuId: body.tuId,
    fName: body.fName,
    lName: body.lName,
    password: body.password,
  };

  const missing = Object.entries(requiredFields)
    .filter(([, value]) => typeof value === "undefined" || value === null)
    .map(([key]) => key);
  if (missing.length > 0) {
    return res
      .status(400)
      .json({
        error: `Missing required field${missing.length > 1 ? "s" : ""}: ${missing.join(", ")}.`,
      });
  }

  if (users.has(Number(id))) {
    return res.status(409).json({ error: `User id '${id}' already exists.` });
  }

  const duplicateTu = Array.from(users.values()).find(
    (user) => user.tuId === String(body.tuId)
  );
  if (duplicateTu) {
    return res
      .status(409)
      .json({ error: `User with tuId '${body.tuId}' already exists.` });
  }

  const safeLocation = {
    latitude: Number(body.location?.latitude) || 0,
    longitude: Number(body.location?.longitude) || 0,
  };

  const newUser = {
    id,
    tuId: String(body.tuId),
    fName: String(body.fName),
    lName: String(body.lName),
    password: String(body.password),
    isSharing: Boolean(body.isSharing),
    verified: Boolean(body.verified),
    location: safeLocation,
    profileImage: body.profileImage ? String(body.profileImage) : null,
  };

  users.set(id, newUser);
  const { password: _password, ...safeUser } = newUser;
  recordLog(
    `Created user ${safeUser.id} (${safeUser.fName} ${safeUser.lName}) verified=${safeUser.verified}`
  );
  return res.status(201).json(safeUser);
});

app.get("/validations", (req, res) => {
  let result = Array.from(validations.values());
  if (req.query.status) {
    result = result.filter((entry) => entry.status === req.query.status);
  }
  if (typeof req.query.hasImage !== "undefined") {
    const shouldHaveImage = req.query.hasImage === "true";
    result = result.filter((entry) =>
      shouldHaveImage ? Boolean(entry.imageUrl) : !entry.imageUrl
    );
  }
  return res.json(result);
});

app.post("/requests", (req, res) => {
  const { tuId, imageUrl } = req.body || {};
  if (!tuId) {
    return res.status(400).json({ error: "tuId is required." });
  }

  const { error, user } = getUserByTuId(String(tuId));
  if (error) {
    return res.status(404).json({ error });
  }

  const existing = validations.get(user.tuId);
  if (existing && existing.status === "pending") {
    return res
      .status(409)
      .json({ error: `Validation for '${user.tuId}' is already pending.` });
  }

  const record = createValidationRecord(user.tuId, imageUrl);
  validations.set(user.tuId, record);
  recordLog(`Validation request opened for ${user.tuId}`);
  return res.status(201).json(record);
});

app.delete("/requests/:tuId", (req, res) => {
  const deleted = validations.delete(req.params.tuId);
  if (deleted) {
    recordLog(`Validation request deleted for ${req.params.tuId}`);
  }
  return res.status(deleted ? 204 : 404).end();
});

app.delete("/requests", (_req, res) => {
  validations.clear();
  recordLog("All validation requests cleared");
  return res.status(204).end();
});

app.post("/validations/:tuId/decision", (req, res) => {
  const { tuId } = req.params;
  const record = validations.get(tuId);
  if (!record) {
    return res
      .status(404)
      .json({ error: `Validation for tuId '${tuId}' not found.` });
  }

  const { verified } = req.body;
  if (typeof verified !== "boolean") {
    return res.status(400).json({ error: "verified must be a boolean." });
  }

  const { error, user } = getUserByTuId(tuId);
  if (error) {
    return res.status(404).json({ error });
  }

  user.verified = verified;
  users.set(user.id, user);

  record.status = verified ? "approved" : "rejected";
  record.completedAt = new Date().toISOString();
  validations.set(tuId, record);
  recordLog(`Validation ${tuId} decision -> ${record.status}`);
  return res.json({ user, validation: record });
});

app.patch("/users/:id/location", (req, res) => {
  const { error, user } = getUser(req.params.id);
  if (error) {
    return res.status(404).json({ error });
  }

  const { latitude, longitude } = req.body;
  if (
    typeof latitude !== "number" ||
    typeof longitude !== "number" ||
    Number.isNaN(latitude) ||
    Number.isNaN(longitude)
  ) {
    return res
      .status(400)
      .json({ error: "latitude and longitude must be numbers." });
  }

  user.location = { latitude, longitude };
  users.set(user.id, user);
  recordLog(`Updated location for user ${user.id} -> (${latitude}, ${longitude})`);
  return res.json(user);
});

app.get("/users/:id/health", (req, res) => {
  const { error, user } = getUser(req.params.id);
  if (error) {
    return res.status(404).json({ error });
  }

  return res.json({
    status: "ok",
    id: user.id,
    verified: user.verified,
    isSharing: user.isSharing,
    location: user.location,
  });
});

app.post("/users/:id/validate", (req, res) => {
  const { error, user } = getUser(req.params.id);
  if (error) {
    return res.status(404).json({ error });
  }

  const { verified } = req.body;
  if (typeof verified !== "boolean") {
    return res.status(400).json({ error: "verified must be a boolean." });
  }

  user.verified = verified;
  users.set(user.id, user);
  recordLog(`User ${user.id} verification set to ${verified}`);
  return res.json(user);
});

app.post("/users/:id/toggle-sharing", (req, res) => {
  const { error, user } = getUser(req.params.id);
  if (error) {
    return res.status(404).json({ error });
  }

  user.isSharing = !user.isSharing;
  users.set(user.id, user);
  recordLog(`User ${user.id} sharing toggled to ${user.isSharing}`);
  return res.json(user);
});

app.delete("/users/:id", (req, res) => {
  const { error, user } = getUser(req.params.id);
  if (error) {
    return res.status(404).json({ error });
  }
  users.delete(user.id);
  validations.delete(user.tuId);
  recordLog(`Deleted user ${user.id} (${user.fName} ${user.lName})`);
  return res.status(204).end();
});

app.delete("/users", (_req, res) => {
  users.clear();
  validations.clear();
  recordLog("All users and validations deleted");
  return res.status(204).end();
});

app.post("/admin/reset", (_req, res) => {
  resetState();
  recordLog("Server state reset to seed data");
  return res.status(200).json({ ok: true });
});

app.get("/health", (_req, res) => {
  return res.json({
    status: "ok",
    uptimeSeconds: process.uptime(),
    userCount: users.size,
  });
});

app.post("/login", (req, res) => {
  const tuId = req.body?.tuId ?? req.query?.tuId;
  const password = req.body?.password ?? req.query?.password;

  if (!tuId || !password) {
    logLoginAttempt(tuId, password, "missing-params");
    return res.status(400).json({ error: "tuId and password are required." });
  }

  const { error, user } = getUserByTuId(tuId);
  if (error) {
    logLoginAttempt(tuId, password, "invalid-user");
    return res.status(401).json({ error: "Invalid credentials." });
  }

  if (user.password !== password) {
    logLoginAttempt(tuId, password, "invalid-password");
    return res.status(401).json({ error: "Invalid credentials." });
  }

  logLoginAttempt(tuId, password, "success");
  const { password: _password, ...safeUser } = user;
  return res.json({ success: true, user: safeUser });
});

app.get("/logs", (req, res) => {
  const limitParam = Number(req.query.limit);
  const limit =
    Number.isFinite(limitParam) && limitParam > 0
      ? Math.min(Math.floor(limitParam), LOG_BUFFER_LIMIT)
      : LOG_BUFFER_LIMIT;
  const recent = logBuffer.slice(-limit);
  return res.json(recent);
});

const PORT = process.env.PORT || 3000;
app.listen(PORT, () => {
  recordLog(`TURServer running on port ${PORT}`);
});
