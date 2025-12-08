const express = require("express");
const { createHash } = require("crypto");
const fs = require("fs");
const path = require("path");

const LOG_BUFFER_LIMIT = 400;
const LOGIN_STALE_MS = 1000 * 30; // 30 seconds
const logBuffer = [];
const CHAT_RETENTION_MS = 1000 * 60 * 60 * 24 * 7;
const DATA_FILE = path.join(__dirname, "data.json");
const DATA_VERSION = 5;
const PERSIST_DEBOUNCE_MS = 250;
let nextMessageId = 1;
let nextRideId = 1;
let persistTimer = null;
let pendingPersist = false;
let changeCounter = 0;
let autosaveEnabled = true;
let isSaving = false;
/** @type {Array<{id:number, senderId:number, receiverId:number, message:string, timestamp:string}>} */
const chatMessages = [];
/** @type {Array<{id:number,riderId:number,sharerId:number|null,pickup:{latitude:number,longitude:number},destination:{latitude:number,longitude:number},price:number,status:"searching"|"offered"|"accepted"|"sharing"|"enroute"|"arrived"|"complete"|"canceled",createdAt:string,updatedAt:string}>} */
const rides = [];
/** @type {Array<{id:number,riderId:number,sharerId:number|null,pickup:{latitude:number,longitude:number},destination:{latitude:number,longitude:number},price:number,status:string,createdAt:string,updatedAt:string,completedAt?:string,canceledAt?:string}>} */
const rideHistory = [];
/** @type {Array<{id:number,name:string,description:string,host:string,location:string,latitude:number,longitude:number,start:string,end:string,source?:string}>} */
const events = [];
let nextEventId = 1;
/** @type {Map<number,{userId:number,loggedIn:boolean,timestamp:string}>} */
const loginHeartbeats = new Map();
/** @type {Map<number,{userId:number,isDev:boolean}>} */
const devUsers = new Map();
/** @type {Set<number>} users that are currently simulation-locked (ignore external location updates) */
const devSimLocked = new Set();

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

const purgeOldMessages = () => {
  if (chatMessages.length === 0) {
    return;
  }
  const cutoff = Date.now() - CHAT_RETENTION_MS;
  const filtered = chatMessages.filter((entry) => {
    const stamp = Date.parse(entry.timestamp);
    if (Number.isNaN(stamp)) {
      return false;
    }
    return stamp >= cutoff;
  });
  if (filtered.length !== chatMessages.length) {
    chatMessages.length = 0;
    chatMessages.push(...filtered);
    markDirty();
  }
};

const clearAllMessages = () => {
  chatMessages.length = 0;
  nextMessageId = 1;
  markDirty();
};

const removeMessagesForUser = (userId) => {
  const filtered = chatMessages.filter(
    (entry) => entry.senderId !== userId && entry.receiverId !== userId
  );
  if (filtered.length !== chatMessages.length) {
    chatMessages.length = 0;
    chatMessages.push(...filtered);
    markDirty();
  }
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
 * @property {boolean} [simulated]
 */

const app = express();
// Allow larger payloads so registration photos don't 413
app.use(express.json({ limit: "25mb" }));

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
      simulated: false,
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
      simulated: false,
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

/**
 * Represents a pending registration that needs admin approval
 * @typedef {Object} PendingRegistration
 * @property {string} tuId
 * @property {string} fName
 * @property {string} lName
 * @property {string} password
 * @property {string | null} imageBase64
 * @property {"pending"|"approved"|"rejected"} status
 * @property {string} submittedAt
 * @property {string | null} decidedAt
 */

/** @type {Map<string, PendingRegistration>} */
const pendingRegistrations = new Map();

const ensureDataFileDir = () => {
  const dir = path.dirname(DATA_FILE);
  if (!fs.existsSync(dir)) {
    fs.mkdirSync(dir, { recursive: true });
  }
};

const persistStateToDisk = (forced = false, callback) => {
  if (!forced && !pendingPersist && !isSaving) {
    if (typeof callback === "function") {
      callback(null);
    }
    return;
  }
  if (isSaving) {
    setTimeout(() => persistStateToDisk(forced, callback), 100);
    return;
  }
  const snapshot = changeCounter;
  isSaving = true;
  ensureDataFileDir();
  const payload = {
    version: DATA_VERSION,
    users: Array.from(users.values()),
    validations: Array.from(validations.values()),
    pendingRegistrations: Array.from(pendingRegistrations.values()),
    messages: chatMessages,
    rides,
    rideHistory,
    events,
    loginHeartbeats: Array.from(loginHeartbeats.values()),
    devUsers: Array.from(devUsers.values()),
    devSimLocked: Array.from(devSimLocked.values()),
    nextMessageId,
    nextRideId,
    nextEventId,
  };
  fs.writeFile(DATA_FILE, JSON.stringify(payload, null, 2), "utf-8", (err) => {
    isSaving = false;
    if (err) {
      console.error("Failed to persist state:", err);
    } else if (snapshot === changeCounter) {
      pendingPersist = false;
    }
    if (typeof callback === "function") {
      callback(err);
    }
    if (pendingPersist && autosaveEnabled && !persistTimer) {
      schedulePersist();
    }
  });
};

const schedulePersist = () => {
  if (!autosaveEnabled || persistTimer) {
    return;
  }
  persistTimer = setTimeout(() => {
    persistTimer = null;
    persistStateToDisk();
  }, PERSIST_DEBOUNCE_MS);
};

const markDirty = () => {
  changeCounter += 1;
  pendingPersist = true;
  if (autosaveEnabled) {
    schedulePersist();
  }
};

const deleteDataFile = () => {
  try {
    fs.unlinkSync(DATA_FILE);
  } catch (err) {
    if (err?.code !== "ENOENT") {
      console.error("Failed to delete data file:", err);
    }
  }
};

const coerceUser = (raw) => {
  const id = Number(raw?.id);
  if (!Number.isFinite(id)) {
    return null;
  }
  return {
    id,
    tuId: String(raw?.tuId ?? ""),
    fName: String(raw?.fName ?? ""),
    lName: String(raw?.lName ?? ""),
    password: String(raw?.password ?? ""),
    isSharing: Boolean(raw?.isSharing),
    verified: Boolean(raw?.verified),
    location: {
      latitude: Number(raw?.location?.latitude) || 0,
      longitude: Number(raw?.location?.longitude) || 0,
    },
    profileImage:
      typeof raw?.profileImage === "string" ? raw.profileImage : null,
    simulated: Boolean(raw?.simulated),
  };
};

const coercePendingRegistration = (raw) => {
  if (!raw?.tuId) {
    return null;
  }
  const status =
    raw.status === "approved" || raw.status === "rejected"
      ? raw.status
      : "pending";
  return {
    tuId: String(raw.tuId),
    fName: String(raw?.fName ?? ""),
    lName: String(raw?.lName ?? ""),
    password: String(raw?.password ?? ""),
    imageBase64: typeof raw?.imageBase64 === "string" ? raw.imageBase64 : null,
    status,
    submittedAt: raw?.submittedAt || new Date().toISOString(),
    decidedAt: raw?.decidedAt || null,
  };
};

const loadPersistentState = () => {
  if (!fs.existsSync(DATA_FILE)) {
    persistStateToDisk(true);
    return;
  }
  try {
    const text = fs.readFileSync(DATA_FILE, "utf-8");
    const data = JSON.parse(text);
    if (Array.isArray(data.users)) {
      users.clear();
      data.users.forEach((entry) => {
        const user = coerceUser(entry);
        if (user) {
          users.set(user.id, user);
        }
      });
      if (users.size === 0) {
        seedUsers().forEach(([id, user]) => users.set(id, user));
      }
    }
    if (Array.isArray(data.validations)) {
      validations.clear();
      data.validations.forEach((entry) => {
        if (!entry || !entry.tuId) {
          return;
        }
        validations.set(String(entry.tuId), {
          tuId: String(entry.tuId),
          imageUrl:
            typeof entry.imageUrl === "string" ? entry.imageUrl : entry.imageUrl ?? null,
          status:
            entry.status === "approved" ||
            entry.status === "rejected" ||
            entry.status === "pending"
              ? entry.status
              : "pending",
          submittedAt: entry.submittedAt || new Date().toISOString(),
          completedAt: entry.completedAt || undefined,
        });
      });
      if (validations.size === 0) {
        seedValidations().forEach(([key, record]) => validations.set(key, record));
      }
    }
    if (Array.isArray(data.pendingRegistrations)) {
      pendingRegistrations.clear();
      data.pendingRegistrations.forEach((entry) => {
        const record = coercePendingRegistration(entry);
        if (record) {
          pendingRegistrations.set(record.tuId, record);
        }
      });
    }
    chatMessages.length = 0;
    if (Array.isArray(data.messages)) {
      data.messages.forEach((entry) => {
        const senderId = Number(entry?.senderId);
        const receiverId = Number(entry?.receiverId);
        if (!Number.isFinite(senderId) || !Number.isFinite(receiverId)) {
          return;
        }
        const id = Number(entry?.id);
        chatMessages.push({
          id: Number.isFinite(id) && id > 0 ? id : chatMessages.length + 1,
          senderId,
          receiverId,
          message: String(entry?.message ?? ""),
          timestamp: entry?.timestamp || new Date().toISOString(),
        });
      });
    }
    purgeOldMessages();
    if (chatMessages.length > 0) {
      nextMessageId =
        Math.max(...chatMessages.map((entry) => Number(entry.id) || 0)) + 1;
    } else {
      nextMessageId = 1;
    }
    rides.length = 0;
    rideHistory.length = 0;
    events.length = 0;
    if (Array.isArray(data.rides)) {
      data.rides.forEach((entry) => {
        const rideId = Number(entry?.id);
        const riderId = Number(entry?.riderId);
        const sharerId = entry?.sharerId === null ? null : Number(entry?.sharerId);
        if (!Number.isFinite(rideId) || !Number.isFinite(riderId)) {
          return;
        }
        rides.push({
          id: rideId,
          riderId,
          sharerId: Number.isFinite(sharerId) ? sharerId : null,
          pickup: {
            latitude: Number(entry?.pickup?.latitude) || 0,
            longitude: Number(entry?.pickup?.longitude) || 0,
          },
          destination: {
            latitude: Number(entry?.destination?.latitude) || 0,
            longitude: Number(entry?.destination?.longitude) || 0,
          },
          price: Number.isFinite(entry?.price) ? Number(entry.price) : 0,
          status:
            entry?.status === "offered" ||
            entry?.status === "accepted" ||
            entry?.status === "sharing" ||
            entry?.status === "enroute" ||
            entry?.status === "arrived" ||
            entry?.status === "complete" ||
            entry?.status === "canceled"
              ? entry.status
              : "searching",
          createdAt: entry?.createdAt || new Date().toISOString(),
          updatedAt: entry?.updatedAt || new Date().toISOString(),
        });
      });
    }
    if (Array.isArray(data.rideHistory)) {
      data.rideHistory.forEach((entry) => {
        const rideId = Number(entry?.id);
        const riderId = Number(entry?.riderId);
        const sharerId = entry?.sharerId === null ? null : Number(entry?.sharerId);
        if (!Number.isFinite(rideId) || !Number.isFinite(riderId)) {
          return;
        }
        rideHistory.push({
          id: rideId,
          riderId,
          sharerId: Number.isFinite(sharerId) ? sharerId : null,
          pickup: {
            latitude: Number(entry?.pickup?.latitude) || 0,
            longitude: Number(entry?.pickup?.longitude) || 0,
          },
          destination: {
            latitude: Number(entry?.destination?.latitude) || 0,
            longitude: Number(entry?.destination?.longitude) || 0,
          },
          price: Number.isFinite(entry?.price) ? Number(entry.price) : 0,
          status: String(entry?.status || "complete"),
          createdAt: entry?.createdAt || new Date().toISOString(),
          updatedAt: entry?.updatedAt || new Date().toISOString(),
          completedAt: entry?.completedAt || undefined,
          canceledAt: entry?.canceledAt || undefined,
        });
      });
    }
    if (Array.isArray(data.events)) {
      data.events.forEach((entry) => {
        const id = Number(entry?.id);
        if (!Number.isFinite(id)) {
          return;
        }
        events.push({
          id,
          name: String(entry?.name ?? ""),
          description: String(entry?.description ?? ""),
          host: String(entry?.host ?? ""),
          location: String(entry?.location ?? ""),
          latitude: Number(entry?.latitude) || 0,
          longitude: Number(entry?.longitude) || 0,
          start: entry?.start || new Date().toISOString(),
          end: entry?.end || entry?.start || new Date().toISOString(),
          source: entry?.source ? String(entry.source) : undefined,
        });
      });
    }
    if (rides.length > 0) {
      nextRideId = Math.max(...rides.map((entry) => Number(entry.id) || 0)) + 1;
    } else {
      nextRideId = 1;
    }
    if (Array.isArray(data.events) && data.events.length > 0) {
      nextEventId = Math.max(...events.map((entry) => Number(entry.id) || 0)) + 1;
    } else {
      nextEventId = 1;
    }
    loginHeartbeats.clear();
    if (Array.isArray(data.loginHeartbeats)) {
      data.loginHeartbeats.forEach((entry) => {
        const userId = Number(entry?.userId);
        const loggedIn = Boolean(entry?.loggedIn);
        const timestamp = entry?.timestamp || new Date().toISOString();
        if (!Number.isFinite(userId)) {
          return;
        }
        loginHeartbeats.set(userId, { userId, loggedIn, timestamp });
      });
    }
    devUsers.clear();
    if (Array.isArray(data.devUsers)) {
      data.devUsers.forEach((entry) => {
        const userId = Number(entry?.userId);
        if (!Number.isFinite(userId)) return;
        devUsers.set(userId, { userId, isDev: Boolean(entry?.isDev) });
      });
    }
    devSimLocked.clear();
    if (Array.isArray(data.devSimLocked)) {
      data.devSimLocked.forEach((uid) => {
        const n = Number(uid);
        if (Number.isFinite(n)) {
          devSimLocked.add(n);
        }
      });
    }
    pendingPersist = false;
    changeCounter = 0;
  } catch (err) {
    console.error("Failed to load persistent state:", err);
    persistStateToDisk(true);
  }
};

loadPersistentState();

const resetState = () => {
  users.clear();
  seedUsers().forEach(([id, user]) => users.set(id, user));
  validations.clear();
  seedValidations().forEach(([key, record]) => validations.set(key, record));
  rides.length = 0;
  rideHistory.length = 0;
  events.length = 0;
  devUsers.clear();
  devSimLocked.clear();
  pendingRegistrations.clear();
  nextRideId = 1;
  nextEventId = 1;
  loginHeartbeats.clear();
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

const computeNextRideId = () => {
  if (rides.length === 0) {
    return 1;
  }
  return Math.max(...rides.map((ride) => Number(ride.id) || 0)) + 1;
};

const getRide = (id) => {
  const parsedId = Number(id);
  if (Number.isNaN(parsedId)) {
    return { error: `Invalid ride id '${id}'.` };
  }
  const ride = rides.find((entry) => entry.id === parsedId);
  if (!ride) {
    return { error: `Ride with id '${parsedId}' not found.` };
  }
  return { ride };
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

const isDevUser = (userId) => {
  const entry = devUsers.get(Number(userId));
  return Boolean(entry?.isDev);
};

const lockDevSim = (userId) => devSimLocked.add(Number(userId));
const unlockDevSim = (userId) => devSimLocked.delete(Number(userId));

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

const createUserFromRegistration = (record) => {
  const id = computeNextUserId();
  const newUser = {
    id,
    tuId: record.tuId,
    fName: record.fName,
    lName: record.lName,
    password: record.password,
    isSharing: false,
    verified: true,
    location: { latitude: 0, longitude: 0 },
    profileImage: record.imageBase64 ?? null,
    simulated: false,
  };
  users.set(id, newUser);
  const { password: _password, ...safeUser } = newUser;
  return safeUser;
};

const redactRegistration = (record) => {
  if (!record) return record;
  const { password: _password, ...safe } = record;
  return safe;
};

const extractImageBuffer = (record) => {
  if (!record?.imageBase64) return null;
  const raw = String(record.imageBase64);
  const base64 = raw.startsWith("data:") ? raw.split(",").slice(1).join(",") : raw;
  try {
    return Buffer.from(base64, "base64");
  } catch (_err) {
    return null;
  }
};

const hashSecret = (value) => {
  return createHash("sha256").update(String(value || "")).digest("hex");
};

const TOWSON_LAT_RANGE = [39.37, 39.42];
const TOWSON_LON_RANGE = [-76.64, -76.57];

const logLoginAttempt = (tuId, password, status) => {
  const timestamp = new Date().toISOString();
  recordLog(
    `[${timestamp}] LOGIN ${status} tuId=${tuId || "<missing>"} password=${password ?? "<missing>"}`
  );
};

const archiveRide = (ride, { completedAt, canceledAt }) => {
  if (!ride) return;
  const existingIdx = rideHistory.findIndex((r) => r.id === ride.id);
  const entry = {
    ...ride,
    completedAt: completedAt || ride.completedAt,
    canceledAt: canceledAt || ride.canceledAt,
    status: ride.status,
  };
  if (existingIdx >= 0) {
    rideHistory.splice(existingIdx, 1, entry);
  } else {
    rideHistory.push(entry);
  }
};

const isUserBusy = (userId) => {
  return rides.some(
    (ride) =>
      (ride.riderId === userId || ride.sharerId === userId) &&
      ["offered", "accepted", "enroute", "sharing", "arrived"].includes(ride.status)
  );
};

const distanceMeters = (a, b) => {
  const toRad = (deg) => (deg * Math.PI) / 180;
  const R = 6371e3;
  const dLat = toRad(b.latitude - a.latitude);
  const dLon = toRad(b.longitude - a.longitude);
  const lat1 = toRad(a.latitude);
  const lat2 = toRad(b.latitude);
  const h =
    Math.sin(dLat / 2) * Math.sin(dLat / 2) +
    Math.cos(lat1) * Math.cos(lat2) * Math.sin(dLon / 2) * Math.sin(dLon / 2);
  const c = 2 * Math.atan2(Math.sqrt(h), Math.sqrt(1 - h));
  return R * c;
};

app.get("/users", (req, res) => {
  let result = Array.from(users.values());
  const includeSimulated = req.query.includeSimulated === "true";
  if (!includeSimulated) {
    result = result.filter((user) => !user.simulated);
  }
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
    simulated: Boolean(body.simulated),
  };

  users.set(id, newUser);
  const { password: _password, ...safeUser } = newUser;
  recordLog(
    `Created user ${safeUser.id} (${safeUser.fName} ${safeUser.lName}) verified=${safeUser.verified}`
  );
  markDirty();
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

app.get("/registrations", (req, res) => {
  let result = Array.from(pendingRegistrations.values());
  if (req.query.status) {
    result = result.filter((entry) => entry.status === req.query.status);
  }
  return res.json(result.map(redactRegistration));
});

app.post("/registrations", (req, res) => {
  const { tuId, fName, lName, password, imageBase64 } = req.body || {};
  const required = { tuId, fName, lName, password, imageBase64 };
  const missing = Object.entries(required)
    .filter(([, value]) => typeof value === "undefined" || value === null || value === "")
    .map(([key]) => key);
  if (missing.length > 0) {
    return res
      .status(400)
      .json({ error: `Missing required field${missing.length > 1 ? "s" : ""}: ${missing.join(", ")}.` });
  }

  const { error: userError } = getUserByTuId(String(tuId));
  if (!userError) {
    return res.status(409).json({ error: `User with tuId '${tuId}' already exists.` });
  }
  const existingPending = pendingRegistrations.get(String(tuId));
  if (existingPending && existingPending.status === "pending") {
    return res.status(409).json({ error: `Registration for '${tuId}' is already pending.` });
  }

  const record = {
    tuId: String(tuId),
    fName: String(fName),
    lName: String(lName),
    password: String(password),
    imageBase64: String(imageBase64),
    status: "pending",
    submittedAt: new Date().toISOString(),
    decidedAt: null,
  };
  pendingRegistrations.set(record.tuId, record);
  recordLog(`Registration opened for ${record.tuId}`);
  markDirty();
  return res.status(201).json(redactRegistration(record));
});

app.post("/registrations/:tuId/decision", (req, res) => {
  const tuId = req.params.tuId;
  const record = pendingRegistrations.get(tuId);
  if (!record) {
    return res.status(404).json({ error: `Registration for '${tuId}' not found.` });
  }
  if (record.status !== "pending") {
    return res.status(409).json({ error: `Registration for '${tuId}' already ${record.status}.` });
  }
  const approved = Boolean(req.body?.approved);
  const duplicate = Array.from(users.values()).find((u) => u.tuId === tuId);
  if (approved && duplicate) {
    return res.status(409).json({ error: `User with tuId '${tuId}' already exists.` });
  }

  record.status = approved ? "approved" : "rejected";
  record.decidedAt = new Date().toISOString();
  pendingRegistrations.set(tuId, record);

  let user = null;
  if (approved) {
    user = createUserFromRegistration(record);
    recordLog(`Registration approved and user created for ${tuId}`);
  } else {
    recordLog(`Registration rejected for ${tuId}`);
  }
  markDirty();
  return res.json({ registration: redactRegistration(record), user });
});

app.get("/registrations/:tuId/photo", (req, res) => {
  const tuId = req.params.tuId;
  const record = pendingRegistrations.get(tuId);
  if (!record) {
    return res.status(404).json({ error: `Registration for '${tuId}' not found.` });
  }
  const buffer = extractImageBuffer(record);
  if (!buffer) {
    return res.status(404).json({ error: `No image available for '${tuId}'.` });
  }
  res.setHeader("Content-Type", "image/jpeg");
  return res.send(buffer);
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
  markDirty();
  return res.status(201).json(record);
});

app.delete("/requests/:tuId", (req, res) => {
  const deleted = validations.delete(req.params.tuId);
  if (deleted) {
    recordLog(`Validation request deleted for ${req.params.tuId}`);
    markDirty();
  }
  return res.status(deleted ? 204 : 404).end();
});

app.delete("/requests", (_req, res) => {
  validations.clear();
  recordLog("All validation requests cleared");
  markDirty();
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
  markDirty();
  return res.json({ user, validation: record });
});

app.patch("/users/:id/location", (req, res) => {
  const { error, user } = getUser(req.params.id);
  if (error) {
    return res.status(404).json({ error });
  }
  const override =
    req.headers["x-tur-dev-override"] === "1" || req.headers["x-tur-dev-override"] === 1;
  if (devSimLocked.has(user.id) && !override) {
    return res.status(409).json({ error: "User location is locked by dev simulation." });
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
  markDirty();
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
  markDirty();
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
  markDirty();
  return res.json(user);
});

app.delete("/users/:id", (req, res) => {
  const { error, user } = getUser(req.params.id);
  if (error) {
    return res.status(404).json({ error });
  }
  // Remove rides involving this user
  const before = rides.length;
  for (let i = rides.length - 1; i >= 0; i -= 1) {
    if (rides[i].riderId === user.id || rides[i].sharerId === user.id) {
      rides.splice(i, 1);
    }
  }
  users.delete(user.id);
  validations.delete(user.tuId);
  removeMessagesForUser(user.id);
  loginHeartbeats.delete(user.id);
  devUsers.delete(user.id);
  devSimLocked.delete(user.id);
  recordLog(
    `Deleted user ${user.id} (${user.fName} ${user.lName}); removed ${before - rides.length} ride(s)`
  );
  markDirty();
  return res.status(204).end();
});

app.delete("/users", (_req, res) => {
  users.clear();
  validations.clear();
  pendingRegistrations.clear();
  clearAllMessages();
  rides.splice(0, rides.length);
  nextRideId = 1;
  recordLog("All users, validations, and rides deleted");
  loginHeartbeats.clear();
  devUsers.clear();
  devSimLocked.clear();
  markDirty();
  return res.status(204).end();
});

app.post("/admin/reset", (_req, res) => {
  deleteDataFile();
  resetState();
  clearAllMessages();
  recordLog("Server state reset to seed data");
  markDirty();
  persistStateToDisk(true, () => {});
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
  if (user.simulated) {
    logLoginAttempt(tuId, password, "simulated-user");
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

app.get("/messages", (req, res) => {
  purgeOldMessages();
  const userA = Number(req.query.userA);
  const userB = Number(req.query.userB);
  if (!Number.isFinite(userA) || !Number.isFinite(userB)) {
    return res
      .status(400)
      .json({ error: "userA and userB query params are required." });
  }
  if (userA === userB) {
    return res
      .status(400)
      .json({ error: "Choose two different users for a conversation." });
  }
  const first = getUser(userA);
  const second = getUser(userB);
  if (first.error || second.error) {
    return res.status(404).json({ error: "Both users must exist." });
  }

  const conversation = chatMessages
    .filter(
      (entry) =>
        (entry.senderId === userA && entry.receiverId === userB) ||
        (entry.senderId === userB && entry.receiverId === userA)
    )
    .sort((a, b) => {
      const aTime = Date.parse(a.timestamp);
      const bTime = Date.parse(b.timestamp);
      return (Number.isNaN(aTime) ? 0 : aTime) - (Number.isNaN(bTime) ? 0 : bTime);
    });

  return res.json(conversation);
});

app.post("/messages", (req, res) => {
  purgeOldMessages();
  const senderId = Number(req.body?.senderId ?? req.query?.senderId);
  const receiverId = Number(req.body?.receiverId ?? req.query?.receiverId);
  const content = String(req.body?.message ?? req.query?.message ?? "").trim();

  if (
    !Number.isFinite(senderId) ||
    !Number.isFinite(receiverId) ||
    !content.length
  ) {
    return res.status(400).json({
      error: "senderId, receiverId, and non-empty message are required.",
    });
  }

  if (senderId === receiverId) {
    return res
      .status(400)
      .json({ error: "Cannot send a message to the same user." });
  }

  const sender = getUser(senderId);
  const receiver = getUser(receiverId);
  if (sender.error || receiver.error) {
    return res.status(404).json({ error: "Both users must exist." });
  }

  const message = {
    id: nextMessageId++,
    senderId,
    receiverId,
    message: content,
    timestamp: new Date().toISOString(),
  };
  chatMessages.push(message);
  recordLog(`Message ${message.id} ${senderId} -> ${receiverId}`);
  markDirty();
  return res.status(201).json(message);
});

app.get("/messages/conversations", (req, res) => {
  purgeOldMessages();
  const userId = Number(req.query.userId);
  if (!Number.isFinite(userId)) {
    return res.status(400).json({ error: "userId is required." });
  }
  const user = getUser(userId);
  if (user.error) {
    return res.status(404).json({ error: "User not found." });
  }
  /** @type {Map<number,{userId:number,lastMessage:string,lastTimestamp:string}>} */
  const map = new Map();
  chatMessages.forEach((entry) => {
    if (entry.senderId === userId || entry.receiverId === userId) {
      const other = entry.senderId === userId ? entry.receiverId : entry.senderId;
      const ts = Date.parse(entry.timestamp);
      const existing = map.get(other);
      if (!existing || (!Number.isNaN(ts) && ts > Date.parse(existing.lastTimestamp))) {
        map.set(other, {
          userId: other,
          lastMessage: entry.message,
          lastTimestamp: entry.timestamp,
        });
      }
    }
  });
  const result = Array.from(map.values()).sort((a, b) => {
    const ta = Date.parse(a.lastTimestamp);
    const tb = Date.parse(b.lastTimestamp);
    return (Number.isNaN(tb) ? 0 : tb) - (Number.isNaN(ta) ? 0 : ta);
  });
  return res.json(result);
});

app.post("/rides/search", (req, res) => {
  const riderId = Number(req.body?.riderId ?? req.query?.riderId);
  const rawPrice = req.body?.price ?? req.query?.price;
  let price = Number(rawPrice);
  if (rawPrice === "free" || rawPrice === "0" || rawPrice === 0) {
    price = 0;
  }
  if (!Number.isFinite(price) || price < 0) {
    price = 0;
  }
  const pickup = {
    latitude: Number(req.body?.pickup?.latitude),
    longitude: Number(req.body?.pickup?.longitude),
  };
  const destination = {
    latitude: Number(req.body?.destination?.latitude),
    longitude: Number(req.body?.destination?.longitude),
  };
  const forceSearch =
    req.body?.forceSearch === true ||
    req.body?.forceSearch === "true" ||
    req.query?.forceSearch === "true";

  if (!Number.isFinite(riderId)) {
    return res.status(400).json({ error: "riderId is required." });
  }
  const rider = getUser(riderId);
  if (rider.error) {
    return res.status(404).json({ error: "Rider not found." });
  }
  if (
    !Number.isFinite(pickup.latitude) ||
    !Number.isFinite(pickup.longitude) ||
    !Number.isFinite(destination.latitude) ||
    !Number.isFinite(destination.longitude)
  ) {
    return res.status(400).json({ error: "pickup and destination coordinates are required." });
  }
  if (isUserBusy(riderId)) {
    return res.status(409).json({ error: "Rider already has an active ride." });
  }

  const riderIsDev = isDevUser(riderId);

  const candidates = forceSearch || riderIsDev
    ? []
    : Array.from(users.values()).filter(
        (u) => u.isSharing && u.verified && !isUserBusy(u.id)
      );
  let chosen = null;
  if (candidates.length > 0) {
    candidates.sort(
      (a, b) =>
        distanceMeters(a.location, pickup) - distanceMeters(b.location, pickup)
    );
    chosen = candidates[0];
  }

  const ride = {
    id: nextRideId++,
    riderId,
    sharerId: chosen ? chosen.id : null,
    pickup,
    destination,
    price,
    status: chosen ? "accepted" : "searching",
    createdAt: new Date().toISOString(),
    updatedAt: new Date().toISOString(),
  };
  rides.push(ride);
  recordLog(
    `Ride ${ride.id} created for rider ${riderId} -> sharer ${ride.sharerId ?? "pending"} (${ride.status})`
  );
  markDirty();
  return res.status(201).json(ride);
});

// Test helper: create a ride stuck in "searching" (no auto-assign)
app.post("/rides/create-waiting", (req, res) => {
  const riderId = Number(req.body?.riderId ?? req.query?.riderId);
  const pickup = {
    latitude: Number(req.body?.pickup?.latitude),
    longitude: Number(req.body?.pickup?.longitude),
  };
  const destination = {
    latitude: Number(req.body?.destination?.latitude),
    longitude: Number(req.body?.destination?.longitude),
  };
  const priceRaw = req.body?.price ?? req.query?.price ?? 0;
  const price = priceRaw === "free" || priceRaw === "0" || priceRaw === 0 ? 0 : Number(priceRaw) || 0;

  if (!Number.isFinite(riderId)) {
    return res.status(400).json({ error: "riderId is required." });
  }
  const rider = getUser(riderId);
  if (rider.error) {
    return res.status(404).json({ error: "Rider not found." });
  }
  if (
    !Number.isFinite(pickup.latitude) ||
    !Number.isFinite(pickup.longitude) ||
    !Number.isFinite(destination.latitude) ||
    !Number.isFinite(destination.longitude)
  ) {
    return res.status(400).json({ error: "pickup and destination coordinates are required." });
  }
  if (isUserBusy(riderId)) {
    return res.status(409).json({ error: "Rider already has an active ride." });
  }

  const ride = {
    id: nextRideId++,
    riderId,
    sharerId: null,
    pickup,
    destination,
    price,
    status: "searching",
    createdAt: new Date().toISOString(),
    updatedAt: new Date().toISOString(),
  };
  rides.push(ride);
  recordLog(`Ride ${ride.id} created (waiting) for rider ${riderId} -> status ${ride.status}`);
  markDirty();
  return res.status(201).json(ride);
});

app.get("/rides/:id", (req, res) => {
  const { error, ride } = getRide(req.params.id);
  if (error) {
    return res.status(404).json({ error });
  }
  return res.json(ride);
});

app.get("/rides", (req, res) => {
  let result = rides.slice();
  if (req.query.userId) {
    const userId = Number(req.query.userId);
    if (!Number.isFinite(userId)) {
      return res.status(400).json({ error: "userId must be numeric." });
    }
    const role = req.query.role;
    result = result.filter((ride) =>
      role === "rider"
        ? ride.riderId === userId
        : role === "sharer"
        ? ride.sharerId === userId
        : ride.riderId === userId || ride.sharerId === userId
    );
  }
  if (req.query.active === "true") {
    result = result.filter((ride) =>
      ["searching", "offered", "accepted", "sharing", "enroute", "arrived"].includes(
        ride.status
      )
    );
  }
  return res.json(result);
});

app.get("/rides/history", (_req, res) => {
  return res.json(rideHistory);
});

const randomTowsonCoord = () => {
  return {
    latitude: Number((Math.random() * (TOWSON_LAT_RANGE[1] - TOWSON_LAT_RANGE[0]) + TOWSON_LAT_RANGE[0]).toFixed(6)),
    longitude: Number((Math.random() * (TOWSON_LON_RANGE[1] - TOWSON_LON_RANGE[0]) + TOWSON_LON_RANGE[0]).toFixed(6)),
  };
};

const parseICSDate = (value) => {
  if (!value) return new Date().toISOString();
  const cleaned = String(value).replace(/^DTSTART(:|;TZID=[^:]+:)/, "");
  // Expecting format YYYYMMDDTHHmmssZ
  const iso =
    cleaned.length >= 15
      ? `${cleaned.slice(0, 4)}-${cleaned.slice(4, 6)}-${cleaned.slice(6, 8)}T${cleaned.slice(
          9,
          11
        )}:${cleaned.slice(11, 13)}:${cleaned.slice(13, 15)}Z`
      : cleaned;
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? new Date().toISOString() : d.toISOString();
};

const createEventRecord = (payload) => {
  const id = nextEventId++;
  const coord =
    Number.isFinite(payload.latitude) && Number.isFinite(payload.longitude)
      ? { latitude: payload.latitude, longitude: payload.longitude }
      : randomTowsonCoord();
  return {
    id,
    name: String(payload.name || `Event ${id}`),
    description: String(payload.description || ""),
    host: String(payload.host || "Towson University"),
    location: String(payload.location || "Towson, MD"),
    latitude: Number(coord.latitude) || 0,
    longitude: Number(coord.longitude) || 0,
    start: payload.start || new Date().toISOString(),
    end: payload.end || payload.start || new Date().toISOString(),
    source: payload.source ? String(payload.source) : undefined,
  };
};

const loadDefaultEventsFromFile = (opts = { clear: false }) => {
  const defaultsPath = path.join(__dirname, "events-defaults.json");
  if (!fs.existsSync(defaultsPath)) {
    return 0;
  }
  const raw = fs.readFileSync(defaultsPath, "utf-8");
  let parsed = [];
  try {
    parsed = JSON.parse(raw);
  } catch (err) {
    console.error("Failed to parse events-defaults.json:", err);
    return 0;
  }
  if (!Array.isArray(parsed) || parsed.length === 0) {
    return 0;
  }
  if (opts.clear) {
    events.splice(0, events.length);
    nextEventId = 1;
  }
  parsed.forEach((entry) => {
    const record = createEventRecord({
      name: entry.name,
      description: entry.description,
      host: entry.host,
      location: entry.location,
      latitude: entry.latitude,
      longitude: entry.longitude,
      start: entry.start,
      end: entry.end,
      source: entry.source || "towson-default",
    });
    events.push(record);
  });
  markDirty();
  recordLog(`Loaded ${parsed.length} default events${opts.clear ? " (reset)" : ""}`);
  return parsed.length;
};

app.get("/events", (req, res) => {
  let result = events.slice();
  const start = req.query.start ? Date.parse(req.query.start) : null;
  const end = req.query.end ? Date.parse(req.query.end) : null;
  if (start || end) {
    result = result.filter((entry) => {
      const s = Date.parse(entry.start);
      if (Number.isNaN(s)) return false;
      if (start && s < start) return false;
      if (end && s > end) return false;
      return true;
    });
  }
  return res.json(result);
});

app.post("/events", (req, res) => {
  const payload = req.body || {};
  if (!payload.name) {
    return res.status(400).json({ error: "name is required." });
  }
  const record = createEventRecord(payload);
  events.push(record);
  recordLog(`Event ${record.id} created (${record.name})`);
  markDirty();
  return res.status(201).json(record);
});

app.post("/events/random", (_req, res) => {
  const record = createEventRecord({
    name: `Towson Event ${nextEventId}`,
    description: "Generated test event",
    host: "Towson University",
    location: "Towson, MD",
    start: new Date().toISOString(),
    end: new Date(Date.now() + 60 * 60 * 1000).toISOString(),
  });
  events.push(record);
  recordLog(`Random event ${record.id} created`);
  markDirty();
  return res.status(201).json(record);
});

app.delete("/events/:id", (req, res) => {
  const id = Number(req.params.id);
  if (Number.isNaN(id)) {
    return res.status(400).json({ error: "Invalid event id." });
  }
  const idx = events.findIndex((e) => e.id === id);
  if (idx === -1) {
    return res.status(404).json({ error: "Event not found." });
  }
  const [removed] = events.splice(idx, 1);
  recordLog(`Event ${id} deleted`);
  markDirty();
  return res.json(removed);
});

app.delete("/events", (_req, res) => {
  events.splice(0, events.length);
  nextEventId = 1;
  recordLog("All events deleted");
  markDirty();
  return res.status(204).end();
});

app.post("/events/import/towson", async (_req, res) => {
  try {
    const imported = loadDefaultEventsFromFile({ clear: true });
    return res.json({ imported });
  } catch (err) {
    return res.status(500).json({ error: String(err) });
  }
});

app.post("/events/restore-defaults", async (_req, res) => {
  try {
    const imported = loadDefaultEventsFromFile({ clear: true });
    return res.json({ imported });
  } catch (err) {
    return res.status(500).json({ error: String(err) });
  }
});

app.post("/sessions/heartbeat", (req, res) => {
  const userId = Number(req.body?.userId ?? req.query?.userId);
  const loggedIn =
    req.body?.loggedIn === true ||
    req.body?.loggedIn === "true" ||
    req.query?.loggedIn === "true";
  if (!Number.isFinite(userId)) {
    return res.status(400).json({ error: "userId is required." });
  }
  const { error, user } = getUser(userId);
  if (error) {
    return res.status(404).json({ error: "User not found." });
  }
  const timestamp = new Date().toISOString();
  loginHeartbeats.set(userId, { userId, loggedIn, timestamp });
  markDirty();
  return res.json({ ok: true, userId, loggedIn, timestamp });
});

app.get("/sessions/status", (req, res) => {
  const now = Date.now();
  const userId = req.query.userId ? Number(req.query.userId) : null;
  if (userId !== null && !Number.isFinite(userId)) {
    return res.status(400).json({ error: "userId must be numeric." });
  }
  const entries = Array.from(loginHeartbeats.values())
    .filter((entry) => (userId === null ? true : entry.userId === userId))
    .map((entry) => {
      const ts = Date.parse(entry.timestamp);
      const fresh = Number.isNaN(ts) ? false : now - ts < LOGIN_STALE_MS;
      return { ...entry, loggedIn: entry.loggedIn && fresh };
    });
  return res.json(entries);
});

app.post("/dev/users/:id", (req, res) => {
  const userId = Number(req.params.id);
  if (Number.isNaN(userId)) {
    return res.status(400).json({ error: "Invalid user id." });
  }
  const flag =
    req.body?.isDev === true ||
    req.body?.isDev === "true" ||
    req.query?.isDev === "true";
  const { error, user } = getUser(userId);
  if (error) {
    return res.status(404).json({ error });
  }
  devUsers.set(userId, { userId, isDev: Boolean(flag) });
  recordLog(`User ${userId} dev flag set to ${Boolean(flag)}`);
  markDirty();
  return res.json({ userId, isDev: Boolean(flag) });
});

app.get("/dev/users", (_req, res) => {
  return res.json(Array.from(devUsers.values()));
});

app.post("/dev/sim-lock/:id", (req, res) => {
  const userId = Number(req.params.id);
  if (Number.isNaN(userId)) {
    return res.status(400).json({ error: "Invalid user id." });
  }
  const { error } = getUser(userId);
  if (error) {
    return res.status(404).json({ error });
  }
  devSimLocked.add(userId);
  return res.json({ userId, locked: true });
});

app.post("/dev/sim-unlock/:id", (req, res) => {
  const userId = Number(req.params.id);
  if (Number.isNaN(userId)) {
    return res.status(400).json({ error: "Invalid user id." });
  }
  devSimLocked.delete(userId);
  return res.json({ userId, locked: false });
});

app.post("/rides/:id/accept", (req, res) => {
  const { error, ride } = getRide(req.params.id);
  if (error) {
    return res.status(404).json({ error });
  }
  const sharerId = Number(req.body?.sharerId ?? req.query?.sharerId);
  if (!Number.isFinite(sharerId)) {
    return res.status(400).json({ error: "sharerId is required." });
  }
  const sharer = getUser(sharerId);
  if (sharer.error) {
    return res.status(404).json({ error: "Sharer not found." });
  }
  if (ride.status !== "offered" && ride.status !== "searching") {
    return res.status(409).json({ error: `Ride is ${ride.status} and cannot be accepted.` });
  }
  if (isUserBusy(sharerId) && ride.sharerId !== sharerId) {
    return res.status(409).json({ error: "Sharer already has an active ride." });
  }
  ride.sharerId = sharerId;
  ride.status = "accepted";
  ride.updatedAt = new Date().toISOString();
  recordLog(`Ride ${ride.id} accepted by sharer ${sharerId}`);
  markDirty();
  return res.json(ride);
});

app.post("/rides/:id/pickup", (req, res) => {
  const { error, ride } = getRide(req.params.id);
  if (error) {
    return res.status(404).json({ error });
  }
  if (!ride.sharerId) {
    return res.status(409).json({ error: "Ride has no sharer assigned." });
  }
  if (ride.status !== "accepted" && ride.status !== "offered" && ride.status !== "searching") {
    return res.status(409).json({ error: `Ride is ${ride.status} and cannot be marked picked up.` });
  }
  ride.status = "sharing";
  ride.updatedAt = new Date().toISOString();
  recordLog(`Ride ${ride.id} picked up (sharing)`);
  markDirty();
  return res.json(ride);
});

app.post("/rides/:id/complete", (req, res) => {
  const { error, ride } = getRide(req.params.id);
  if (error) {
    return res.status(404).json({ error });
  }
  ride.status = "complete";
  ride.updatedAt = new Date().toISOString();
  archiveRide(ride, { completedAt: ride.updatedAt });
  recordLog(`Ride ${ride.id} marked complete`);
  markDirty();
  return res.json(ride);
});

app.post("/rides/:id/cancel", (req, res) => {
  const { error, ride } = getRide(req.params.id);
  if (error) {
    return res.status(404).json({ error });
  }
  ride.status = "canceled";
  ride.updatedAt = new Date().toISOString();
  archiveRide(ride, { canceledAt: ride.updatedAt });
  recordLog(`Ride ${ride.id} canceled`);
  markDirty();
  return res.json(ride);
});

app.post("/rides/:id/arrived", (req, res) => {
  const { error, ride } = getRide(req.params.id);
  if (error) {
    return res.status(404).json({ error });
  }
  if (!ride.sharerId) {
    return res.status(409).json({ error: "Ride has no sharer assigned." });
  }
  if (!["sharing", "enroute", "accepted"].includes(ride.status)) {
    return res.status(409).json({ error: `Ride is ${ride.status} and cannot be marked arrived.` });
  }
  ride.status = "arrived";
  ride.updatedAt = new Date().toISOString();
  recordLog(`Ride ${ride.id} arrived at destination`);
  markDirty();
  return res.json(ride);
});

app.post("/rides/:id/finish", (req, res) => {
  const { error, ride } = getRide(req.params.id);
  if (error) {
    return res.status(404).json({ error });
  }
  const sharerId = req.body?.sharerId ?? req.query?.sharerId;
  if (ride.sharerId && typeof sharerId !== "undefined" && Number(sharerId) !== ride.sharerId) {
    return res
      .status(403)
      .json({ error: `Sharer mismatch. Ride assigned to ${ride.sharerId}.` });
  }
  if (!["arrived", "sharing", "enroute"].includes(ride.status)) {
    return res.status(409).json({ error: `Ride is ${ride.status} and cannot be finished.` });
  }
  const rider = users.get(ride.riderId);
  const sharer = ride.sharerId ? users.get(ride.sharerId) : null;
  if (!rider || !sharer || !rider.location || !sharer.location) {
    return res.status(409).json({ error: "Rider or sharer location unavailable; cannot finish." });
  }
  const gap = distanceMeters(rider.location, sharer.location);
  if (!Number.isFinite(gap) || gap > 200) {
    return res
      .status(409)
      .json({ error: `Driver and rider must be within 200m to finish (current ${Math.round(gap)}m).` });
  }
  ride.status = "complete";
  ride.updatedAt = new Date().toISOString();
  archiveRide(ride, { completedAt: ride.updatedAt });
  recordLog(`Ride ${ride.id} finished`);
  markDirty();
  return res.json(ride);
});

app.delete("/rides/:id", (req, res) => {
  const parsedId = Number(req.params.id);
  if (Number.isNaN(parsedId)) {
    return res.status(400).json({ error: "Invalid ride id." });
  }
  const idx = rides.findIndex((r) => r.id === parsedId);
  if (idx === -1) {
    return res.status(404).json({ error: "Ride not found." });
  }
  const [removed] = rides.splice(idx, 1);
  archiveRide(removed, {});
  recordLog(`Ride ${parsedId} deleted`);
  markDirty();
  return res.json(removed);
});

app.delete("/rides", (_req, res) => {
  rides.splice(0, rides.length);
  rideHistory.splice(0, rideHistory.length);
  nextRideId = 1;
  recordLog("All rides deleted");
  markDirty();
  return res.status(204).end();
});

app.get("/admin/persistence", (_req, res) => {
  return res.json({
    autosave: autosaveEnabled,
    pending: pendingPersist,
    saving: isSaving,
  });
});

app.post("/admin/persistence", (req, res) => {
  if (typeof req.body?.autosave === "undefined" && typeof req.query?.autosave === "undefined") {
    return res.status(400).json({ error: "autosave is required." });
  }
  const raw = typeof req.body?.autosave !== "undefined" ? req.body.autosave : req.query.autosave;
  const desired =
    raw === true || raw === "true" || raw === 1 || raw === "1" || raw === "on";
  autosaveEnabled = Boolean(desired);
  if (autosaveEnabled && pendingPersist) {
    schedulePersist();
  }
  return res.json({
    autosave: autosaveEnabled,
    pending: pendingPersist,
    saving: isSaving,
  });
});

app.post("/admin/save", (_req, res) => {
  persistStateToDisk(true, (err) => {
    if (err) {
      return res.status(500).json({ error: "Failed to persist state." });
    }
    return res.json({
      ok: true,
      autosave: autosaveEnabled,
      pending: pendingPersist,
      saving: isSaving,
    });
  });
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

// Load default events on startup if none are persisted
if (events.length === 0) {
  loadDefaultEventsFromFile({ clear: true });
}

const PORT = process.env.PORT || 3000;
app.listen(PORT, () => {
  recordLog(`TURServer running on port ${PORT}`);
});
