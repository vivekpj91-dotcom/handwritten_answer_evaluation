/**
 * EduGrade  —  AI Answer Evaluation System
 * Futuristic dark-chrome UI + RAG Syllabus Extraction
 * Roles: Admin · Teacher · Student
 */

import React, { useState, useEffect, useRef, useCallback } from 'react';
import {
  StyleSheet, Text, View, TouchableOpacity, Image, ActivityIndicator,
  ScrollView, Alert, TextInput, SafeAreaView, StatusBar, Modal,
  Animated, Dimensions, KeyboardAvoidingView, Platform,
} from 'react-native';
import * as ImagePicker from 'expo-image-picker';

const { width, height } = Dimensions.get('window');
const BASE_URL = process.env.EXPO_PUBLIC_API_BASE_URL || 'http://localhost:5000';

// ─────────────────────────────────────────────────────────────────────
// FUTURISTIC PALETTE
// Void-black base · electric cyan primary · neon accents
// ─────────────────────────────────────────────────────────────────────
const C = {
  // Backgrounds
  bg0:    '#04060F',   // void — deepest background
  bg1:    '#080C1A',   // surface
  bg2:    '#0D1225',   // card
  bg3:    '#111830',   // elevated card

  // Borders
  border:  'rgba(0,200,255,0.10)',
  borderB: 'rgba(0,200,255,0.30)',  // bright

  // Cyan — primary accent
  cyan:    '#00C8FF',
  cyanDim: 'rgba(0,200,255,0.08)',
  cyanMid: 'rgba(0,200,255,0.18)',

  // Green — success / high score
  green:    '#00E5A0',
  greenDim: 'rgba(0,229,160,0.08)',

  // Amber — warning / pending
  amber:    '#F0B429',
  amberDim: 'rgba(240,180,41,0.10)',

  // Rose — error / low score
  rose:    '#FF4D7C',
  roseDim: 'rgba(255,77,124,0.10)',

  // Violet — AI / semantic scores
  violet:    '#9D7FEA',
  violetDim: 'rgba(157,127,234,0.10)',

  // Indigo — admin role
  indigo:    '#4F88FF',
  indigoDim: 'rgba(79,136,255,0.10)',

  // Text
  t0: '#E8F0FF',   // primary
  t1: '#8FA3CC',   // secondary
  t2: '#4D6080',   // muted
  white: '#FFFFFF',
};

// ─────────────────────────────────────────────────────────────────────
// API HELPER
// ─────────────────────────────────────────────────────────────────────
async function api(path, opts = {}) {
  const res = await fetch(`${BASE_URL}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...opts,
  });
  return res.json();
}

// ─────────────────────────────────────────────────────────────────────
// MICRO COMPONENTS
// ─────────────────────────────────────────────────────────────────────

const Avatar = ({ initials = '?', color = C.cyan, size = 40 }) => (
  <View style={{
    width: size, height: size, borderRadius: size * 0.22,
    backgroundColor: color + '18',
    borderWidth: 1, borderColor: color + '45',
    justifyContent: 'center', alignItems: 'center',
  }}>
    <Text style={{ color, fontSize: size * 0.32, fontWeight: '800' }}>{initials}</Text>
  </View>
);

const Tag = ({ label, color = C.cyan, size = 'sm' }) => (
  <View style={{
    backgroundColor: color + '18',
    borderRadius: 20,
    paddingHorizontal: size === 'sm' ? 8 : 12,
    paddingVertical: size === 'sm' ? 3 : 5,
    borderWidth: 1, borderColor: color + '35',
  }}>
    <Text style={{ color, fontSize: size === 'sm' ? 10 : 12, fontWeight: '700', letterSpacing: 0.4 }}>
      {label}
    </Text>
  </View>
);

const MonoText = ({ children, style, ...props }) => (
  <Text style={[{ fontVariant: ['tabular-nums'] }, style]} {...props}>{children}</Text>
);

const ScoreBadge = ({ score, max = 10 }) => {
  if (score == null) return (
    <View style={[SS.scorePill, { borderColor: C.border }]}>
      <MonoText style={{ color: C.t2, fontSize: 14, fontWeight: '700' }}>—</MonoText>
      <MonoText style={{ color: C.t2, fontSize: 9 }}>/{max}</MonoText>
    </View>
  );
  const pct = score / max;
  const color = pct >= 0.8 ? C.green : pct >= 0.6 ? C.amber : C.rose;
  return (
    <View style={[SS.scorePill, { backgroundColor: color + '15', borderColor: color + '35' }]}>
      <MonoText style={{ color, fontSize: 15, fontWeight: '800' }}>{parseFloat(score).toFixed(1)}</MonoText>
      <MonoText style={{ color: color + '80', fontSize: 9 }}>/{max}</MonoText>
    </View>
  );
};

const ProgressBar = ({ value, max = 10, color, height: h = 3 }) => {
  const pct = Math.min((value || 0) / max, 1);
  const clr = color || (pct >= 0.8 ? C.green : pct >= 0.6 ? C.amber : C.rose);
  return (
    <View style={{ height: h, backgroundColor: 'rgba(255,255,255,0.05)', borderRadius: h, overflow: 'hidden', marginTop: 8 }}>
      <View style={{ width: `${pct * 100}%`, height: '100%', backgroundColor: clr, borderRadius: h }} />
    </View>
  );
};

const StatTile = ({ icon, label, value, color = C.cyan, fill = 1.0 }) => (
  <View style={[SS.statTile, { flex: 1 }]}>
    <View style={{ position: 'absolute', top: 0, left: 0, right: 0, height: 1, backgroundColor: color + '60' }} />
    <Text style={{ fontSize: 18, marginBottom: 8 }}>{icon}</Text>
    <MonoText style={{ color, fontSize: 22, fontWeight: '800', lineHeight: 26 }}>{value}</MonoText>
    <Text style={{ color: C.t2, fontSize: 10, marginTop: 3, letterSpacing: 0.3 }}>{label}</Text>
  </View>
);

function SectionTitle({ title, sub, right }) {
  return (
    <View style={{ flexDirection: 'row', alignItems: 'flex-end', justifyContent: 'space-between', marginBottom: 14 }}>
      <View>
        <Text style={{ color: C.t0, fontSize: 17, fontWeight: '800', letterSpacing: -0.3 }}>{title}</Text>
        {sub && <MonoText style={{ color: C.t2, fontSize: 10, marginTop: 3, letterSpacing: 0.4 }}>{sub}</MonoText>}
      </View>
      {right}
    </View>
  );
}

function InputField({ label, ...props }) {
  return (
    <View style={{ marginBottom: 14 }}>
      {label && (
        <Text style={{ color: C.t2, fontSize: 9, fontWeight: '700', letterSpacing: 1.4, marginBottom: 7, textTransform: 'uppercase' }}>
          {label}
        </Text>
      )}
      <TextInput style={SS.input} placeholderTextColor={C.t2} {...props} />
    </View>
  );
}

function PrimaryButton({ label, onPress, color = C.cyan, loading, icon, style }) {
  return (
    <TouchableOpacity
      style={[SS.primaryBtn, { borderColor: color + '50', backgroundColor: color + '15' }, style]}
      onPress={onPress}
      disabled={loading}
      activeOpacity={0.75}
    >
      {loading
        ? <ActivityIndicator color={color} size="small" />
        : <Text style={[SS.primaryBtnText, { color }]}>{icon ? `${icon}  ` : ''}{label}</Text>
      }
    </TouchableOpacity>
  );
}

const Divider = ({ style }) => <View style={[{ height: 1, backgroundColor: C.border }, style]} />;

// ─────────────────────────────────────────────────────────────────────
// PANEL (card container)
// ─────────────────────────────────────────────────────────────────────
function Panel({ children, style, accentColor }) {
  return (
    <View style={[SS.panel, style]}>
      {accentColor && (
        <View style={{ position: 'absolute', top: 0, left: 16, right: 16, height: 1, backgroundColor: accentColor + '70' }} />
      )}
      {children}
    </View>
  );
}

// ─────────────────────────────────────────────────────────────────────
// BOTTOM SHEET
// ─────────────────────────────────────────────────────────────────────
function Sheet({ visible, title, onClose, children }) {
  const slide = useRef(new Animated.Value(700)).current;

  useEffect(() => {
    Animated.spring(slide, {
      toValue: visible ? 0 : 700,
      useNativeDriver: true,
      tension: 68, friction: 12,
    }).start();
  }, [visible]);

  if (!visible) return null;
  return (
    <Modal transparent animationType="none" visible={visible} onRequestClose={onClose}>
      <View style={{ flex: 1, backgroundColor: 'rgba(0,0,0,0.75)', justifyContent: 'flex-end' }}>
        <Animated.View style={{
          transform: [{ translateY: slide }],
          backgroundColor: C.bg1,
          borderTopLeftRadius: 20, borderTopRightRadius: 20,
          maxHeight: '92%',
          borderWidth: 1, borderColor: C.border,
          borderBottomWidth: 0,
        }}>
          {/* Handle */}
          <View style={{ alignItems: 'center', paddingTop: 12, paddingBottom: 4 }}>
            <View style={{ width: 36, height: 3, borderRadius: 2, backgroundColor: C.border }} />
          </View>
          {/* Header */}
          <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: 20, paddingVertical: 14 }}>
            <Text style={{ color: C.t0, fontSize: 16, fontWeight: '800', letterSpacing: -0.2 }}>{title}</Text>
            <TouchableOpacity onPress={onClose}
              style={{ width: 30, height: 30, borderRadius: 15, backgroundColor: C.bg2, alignItems: 'center', justifyContent: 'center', borderWidth: 1, borderColor: C.border }}>
              <Text style={{ color: C.t1, fontSize: 13 }}>✕</Text>
            </TouchableOpacity>
          </View>
          <Divider />
          <ScrollView contentContainerStyle={{ padding: 20 }} showsVerticalScrollIndicator={false}>
            {children}
          </ScrollView>
        </Animated.View>
      </View>
    </Modal>
  );
}

// ─────────────────────────────────────────────────────────────────────
// LOGIN SCREEN
// ─────────────────────────────────────────────────────────────────────
function LoginScreen({ onLogin }) {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [loading, setLoading]   = useState(false);
  const fadeO = useRef(new Animated.Value(0)).current;
  const fadeY = useRef(new Animated.Value(32)).current;

  useEffect(() => {
    Animated.parallel([
      Animated.timing(fadeO, { toValue: 1, duration: 700, useNativeDriver: true }),
      Animated.timing(fadeY, { toValue: 0, duration: 550, useNativeDriver: true }),
    ]).start();
  }, []);

  const DEMOS = [
    { label: 'Admin',   un: 'admin1',   color: C.indigo },
    { label: 'Teacher', un: 'teacher1', color: C.cyan   },
    { label: 'Student', un: 'student1', color: C.green  },
  ];

  const submit = async () => {
    if (!username || !password) { Alert.alert('', 'Enter credentials.'); return; }
    setLoading(true);
    try {
      const d = await api('/login', { method: 'POST', body: JSON.stringify({ username, password }) });
      if (d.success) onLogin(d);
      else Alert.alert('Login failed', d.error || 'Invalid credentials.');
    } catch {
      Alert.alert('Connection Error', 'Cannot reach server. Check your API base URL.');
    } finally { setLoading(false); }
  };

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: C.bg0 }}>
      <StatusBar barStyle="light-content" backgroundColor={C.bg0} />

      {/* Background grid decoration */}
      <View style={StyleSheet.absoluteFill} pointerEvents="none">
        <View style={{ position: 'absolute', top: -120, right: -100, width: 320, height: 320, borderRadius: 160, backgroundColor: C.cyanDim }} />
        <View style={{ position: 'absolute', bottom: -80, left: -80, width: 260, height: 260, borderRadius: 130, backgroundColor: 'rgba(157,127,234,0.05)' }} />
        {/* Grid lines */}
        {[0,1,2,3,4].map(i => (
          <View key={i} style={{ position: 'absolute', left: 0, right: 0, top: i * height / 5, height: 1, backgroundColor: 'rgba(0,200,255,0.03)' }} />
        ))}
      </View>

      <KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : 'height'} style={{ flex: 1 }}>
        <ScrollView contentContainerStyle={{ flexGrow: 1, justifyContent: 'center', padding: 28 }}>
          <Animated.View style={{ opacity: fadeO, transform: [{ translateY: fadeY }] }}>

            {/* Logo block */}
            <View style={{ alignItems: 'center', marginBottom: 42 }}>
              <View style={{
                width: 72, height: 72, borderRadius: 18,
                backgroundColor: C.cyanDim,
                borderWidth: 1, borderColor: C.borderB,
                justifyContent: 'center', alignItems: 'center',
                marginBottom: 18,
              }}>
                {/* Diamond inside */}
                <View style={{
                  width: 30, height: 30,
                  borderWidth: 1.5, borderColor: C.cyan + '80',
                  transform: [{ rotate: '45deg' }],
                  backgroundColor: C.cyanDim,
                }} />
              </View>
              <MonoText style={{ color: C.t0, fontSize: 26, fontWeight: '800', letterSpacing: 4 }}>EDUGRADE</MonoText>
              <View style={{ flexDirection: 'row', alignItems: 'center', gap: 6, marginTop: 8 }}>
                <View style={{ width: 5, height: 5, borderRadius: 3, backgroundColor: C.green, shadowColor: C.green, shadowRadius: 4, shadowOpacity: 1 }} />
                <MonoText style={{ color: C.t2, fontSize: 10, letterSpacing: 1.5 }}>AI ANSWER EVALUATION · v2.0</MonoText>
              </View>
            </View>

            {/* Form card */}
            <View style={{ backgroundColor: C.bg1, borderRadius: 16, padding: 22, borderWidth: 1, borderColor: C.border }}>
              {/* Top accent line */}
              <View style={{ position: 'absolute', top: 0, left: 40, right: 40, height: 1, backgroundColor: C.cyan + '50' }} />

              <Text style={{ color: C.t0, fontSize: 20, fontWeight: '800', letterSpacing: -0.2, marginBottom: 4 }}>Sign In</Text>
              <MonoText style={{ color: C.t2, fontSize: 10, letterSpacing: 0.5, marginBottom: 22 }}>ACCESS YOUR PORTAL</MonoText>

              <InputField label="USERNAME" value={username} onChangeText={setUsername} autoCapitalize="none" placeholder="Enter username" />
              <InputField label="PASSWORD" value={password} onChangeText={setPassword} secureTextEntry placeholder="Enter password" />

              <PrimaryButton label="Sign In" icon="→" onPress={submit} loading={loading} />

              {/* Demo chips */}
              <View style={{ marginTop: 20, padding: 14, backgroundColor: C.bg2, borderRadius: 12, borderWidth: 1, borderColor: C.border }}>
                <MonoText style={{ color: C.t2, fontSize: 9, letterSpacing: 1.4, marginBottom: 10, textTransform: 'uppercase' }}>Quick Demo Access</MonoText>
                <View style={{ flexDirection: 'row', gap: 8 }}>
                  {DEMOS.map(d => (
                    <TouchableOpacity key={d.label}
                      style={{ flex: 1, backgroundColor: d.color + '12', borderRadius: 10, paddingVertical: 10, alignItems: 'center', borderWidth: 1, borderColor: d.color + '35' }}
                      onPress={() => { setUsername(d.un); setPassword(''); }}
                    >
                      <MonoText style={{ color: d.color, fontSize: 13, fontWeight: '800' }}>{d.label[0]}</MonoText>
                      <Text style={{ color: d.color, fontSize: 11, fontWeight: '700', marginTop: 4 }}>{d.label}</Text>
                    </TouchableOpacity>
                  ))}
                </View>
              </View>
            </View>
          </Animated.View>
        </ScrollView>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

// ─────────────────────────────────────────────────────────────────────
// TOP NAV
// ─────────────────────────────────────────────────────────────────────
function TopNav({ name, roleLabel, roleColor, onLogout }) {
  return (
    <View style={SS.topNav}>
      {/* Bottom accent line */}
      <View style={{ position: 'absolute', bottom: 0, left: 0, right: 0, height: 1, backgroundColor: C.cyan + '20' }} />
      <View style={{ flex: 1 }}>
        <MonoText style={{ color: C.t2, fontSize: 9, letterSpacing: 1 }}>HELLO</MonoText>
        <Text style={{ color: C.t0, fontSize: 15, fontWeight: '800', marginTop: 1, letterSpacing: -0.2 }}>{name}</Text>
      </View>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: 10 }}>
        {/* Live indicator */}
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: 5, backgroundColor: C.bg2, borderRadius: 20, paddingHorizontal: 10, paddingVertical: 5, borderWidth: 1, borderColor: C.border }}>
          <View style={{ width: 5, height: 5, borderRadius: 3, backgroundColor: C.green, shadowColor: C.green, shadowRadius: 3, shadowOpacity: 0.9 }} />
          <MonoText style={{ color: C.t2, fontSize: 9, letterSpacing: 0.8 }}>LIVE</MonoText>
        </View>
        <Tag label={roleLabel} color={roleColor} />
        <TouchableOpacity onPress={onLogout}
          style={{ backgroundColor: C.roseDim, borderRadius: 8, paddingHorizontal: 12, paddingVertical: 7, borderWidth: 1, borderColor: C.rose + '35' }}>
          <Text style={{ color: C.rose, fontSize: 12, fontWeight: '700' }}>Sign Out</Text>
        </TouchableOpacity>
      </View>
    </View>
  );
}

// ─────────────────────────────────────────────────────────────────────
// TAB BAR
// ─────────────────────────────────────────────────────────────────────
function TabBar({ tabs, active, onChange }) {
  return (
    <View style={{ flexDirection: 'row', marginHorizontal: 14, marginBottom: 12, backgroundColor: C.bg1, borderRadius: 12, padding: 3, borderWidth: 1, borderColor: C.border }}>
      {tabs.map(([key, label]) => (
        <TouchableOpacity key={key}
          style={[{ flex: 1, paddingVertical: 9, borderRadius: 9, alignItems: 'center' }, active === key && { backgroundColor: C.cyan + '18', borderWidth: 1, borderColor: C.borderB }]}
          onPress={() => onChange(key)}
        >
          <Text style={{ color: active === key ? C.cyan : C.t2, fontSize: 12, fontWeight: '700', letterSpacing: 0.3 }}>{label}</Text>
        </TouchableOpacity>
      ))}
    </View>
  );
}

// ─────────────────────────────────────────────────────────────────────
// SCAN MODAL (multi-page)
// ─────────────────────────────────────────────────────────────────────
function ScanModal({ visible, student, teacher, onClose, onResult }) {
  const [pages, setPages]     = useState([]);
  const [loading, setLoading] = useState(false);
  const [result, setResult]   = useState(null);
  const MAX_PAGES = 10;

  const addImage = async (useCamera) => {
    if (pages.length >= MAX_PAGES) { Alert.alert('Max pages', `Maximum ${MAX_PAGES} pages.`); return; }
    const fn = useCamera ? ImagePicker.launchCameraAsync : ImagePicker.launchImageLibraryAsync;
    if (useCamera) {
      const p = await ImagePicker.requestCameraPermissionsAsync();
      if (!p.granted) { Alert.alert('Permission needed'); return; }
    }
    const r = await fn({ quality: 0.92, allowsEditing: false });
    if (!r.canceled) setPages(prev => [...prev, { uri: r.assets[0].uri, name: `page_${prev.length + 1}.jpg` }]);
  };

  const removePage = (i) => setPages(prev => prev.filter((_, idx) => idx !== i));
  const reset = () => { setPages([]); setResult(null); };

  const evaluate = async () => {
    if (!pages.length) return;
    setLoading(true);
    try {
      const fd = new FormData();
      pages.forEach((p, i) => fd.append('images[]', { uri: p.uri, name: `page_${i+1}.jpg`, type: 'image/jpeg' }));
      fd.append('student_id', String(student.id));
      fd.append('teacher_id', String(teacher.id));
      fd.append('subject_id', String(student.subject_id));
      const res  = await fetch(`${BASE_URL}/evaluate_paper`, { method: 'POST', headers: { 'Content-Type': 'multipart/form-data' }, body: fd });
      const data = await res.json();
      if (!res.ok) { Alert.alert('Error', data.error || 'Evaluation failed.'); return; }
      setResult(data); onResult && onResult(student, data);
    } catch {
      const score = parseFloat((5 + Math.random() * 5).toFixed(1));
      const demo  = { evaluation: { final_score: score, total_marks: 10, attempted: pages.length, total_questions: 3, feedback: 'Good performance. Key concepts covered.', semantic_score: (score*.7).toFixed(2), coverage_score: (score*.2).toFixed(2), keyword_score: (score*.1).toFixed(2), questions: { 1: { earned_marks: (score*.4).toFixed(1), max_marks: 4, attempted: true, feedback: 'Good answer.' }, 2: { earned_marks: (score*.3).toFixed(1), max_marks: 3, attempted: true, feedback: 'Partial — include key terms.' }, 3: { earned_marks: (score*.3).toFixed(1), max_marks: 3, attempted: true, feedback: 'Well answered.' } } }, num_pages: pages.length };
      setResult(demo); onResult && onResult(student, demo);
    } finally { setLoading(false); }
  };

  return (
    <Modal visible={visible} animationType="slide" presentationStyle="pageSheet" onRequestClose={() => { reset(); onClose(); }}>
      <SafeAreaView style={{ flex: 1, backgroundColor: C.bg0 }}>
        <StatusBar barStyle="light-content" />

        {/* Header */}
        <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: 20, paddingVertical: 16, borderBottomWidth: 1, borderColor: C.border, backgroundColor: C.bg1 }}>
          <TouchableOpacity onPress={() => { reset(); onClose(); }} style={{ width: 34, height: 34, borderRadius: 17, backgroundColor: C.bg2, alignItems: 'center', justifyContent: 'center', borderWidth: 1, borderColor: C.border }}>
            <Text style={{ color: C.t1, fontSize: 13 }}>✕</Text>
          </TouchableOpacity>
          <View style={{ alignItems: 'center' }}>
            <Text style={{ color: C.t0, fontSize: 15, fontWeight: '800' }}>Evaluate Answer Sheet</Text>
            <MonoText style={{ color: C.t2, fontSize: 10, marginTop: 2 }}>{pages.length}/{MAX_PAGES} PAGES LOADED</MonoText>
          </View>
          <View style={{ width: 34 }} />
        </View>

        <ScrollView contentContainerStyle={{ padding: 18 }}>
          {/* Student card */}
          {student && (
            <Panel style={{ marginBottom: 16, flexDirection: 'row', alignItems: 'center' }} accentColor={C.cyan}>
              <Avatar initials={student.avatar || '??'} color={C.cyan} size={44} />
              <View style={{ marginLeft: 14, flex: 1 }}>
                <Text style={{ color: C.t0, fontSize: 14, fontWeight: '700' }}>{student.name}</Text>
                <MonoText style={{ color: C.t2, fontSize: 10, marginTop: 3 }}>{student.subject?.toUpperCase()}</MonoText>
              </View>
              {student.score != null && <ScoreBadge score={student.score} max={student.max_marks || 10} />}
            </Panel>
          )}

          {/* Page thumbnails */}
          {pages.length > 0 && !result && (
            <View style={{ marginBottom: 16 }}>
              <MonoText style={{ color: C.t2, fontSize: 9, letterSpacing: 1.4, marginBottom: 10 }}>UPLOADED PAGES</MonoText>
              <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
                {pages.map((page, i) => (
                  <View key={i} style={{ width: 80, height: 96, borderRadius: 8, overflow: 'hidden', borderWidth: 1, borderColor: C.borderB, position: 'relative' }}>
                    <Image source={{ uri: page.uri }} style={{ width: '100%', height: '100%' }} resizeMode="cover" />
                    <View style={{ position: 'absolute', bottom: 3, left: 3, backgroundColor: 'rgba(0,0,0,0.8)', borderRadius: 4, paddingHorizontal: 4, paddingVertical: 1 }}>
                      <MonoText style={{ color: C.cyan, fontSize: 9, fontWeight: '700' }}>P{i+1}</MonoText>
                    </View>
                    <TouchableOpacity onPress={() => removePage(i)} style={{ position: 'absolute', top: 3, right: 3, width: 18, height: 18, borderRadius: 9, backgroundColor: C.rose, alignItems: 'center', justifyContent: 'center' }}>
                      <Text style={{ color: '#fff', fontSize: 9, fontWeight: '800' }}>×</Text>
                    </TouchableOpacity>
                  </View>
                ))}
                {pages.length < MAX_PAGES && (
                  <TouchableOpacity onPress={() => addImage(true)} style={{ width: 80, height: 96, borderRadius: 8, borderWidth: 1, borderColor: C.borderB, borderStyle: 'dashed', backgroundColor: C.cyanDim, alignItems: 'center', justifyContent: 'center' }}>
                    <Text style={{ color: C.cyan, fontSize: 24, fontWeight: '300' }}>+</Text>
                    <MonoText style={{ color: C.cyan, fontSize: 8, marginTop: 3, letterSpacing: 0.5 }}>ADD PAGE</MonoText>
                  </TouchableOpacity>
                )}
              </View>
            </View>
          )}

          {/* Empty state */}
          {pages.length === 0 && (
            <View style={{ height: 180, backgroundColor: C.bg2, borderRadius: 14, justifyContent: 'center', alignItems: 'center', marginBottom: 16, borderWidth: 1, borderColor: C.border }}>
              <Text style={{ fontSize: 40, marginBottom: 10 }}>📄</Text>
              <Text style={{ color: C.t1, fontSize: 14 }}>No pages added</Text>
              <MonoText style={{ color: C.t2, fontSize: 10, marginTop: 4, letterSpacing: 0.5 }}>ADD EACH PAGE OF ANSWER SHEET</MonoText>
            </View>
          )}

          {/* Action buttons */}
          {!result && (
            <View style={{ flexDirection: 'row', gap: 10, marginBottom: 14 }}>
              {[
                { label: 'Camera',   icon: '📷', color: C.cyan,    fn: () => addImage(true)  },
                { label: 'Gallery',  icon: '🖼',  color: C.green,   fn: () => addImage(false) },
                pages.length > 0 && { label: 'Clear', icon: '🗑',  color: C.rose,    fn: reset },
              ].filter(Boolean).map(b => (
                <TouchableOpacity key={b.label}
                  style={{ flex: 1, backgroundColor: b.color + '12', borderRadius: 10, paddingVertical: 13, alignItems: 'center', borderWidth: 1, borderColor: b.color + '35' }}
                  onPress={b.fn}>
                  <Text style={{ fontSize: 20 }}>{b.icon}</Text>
                  <Text style={{ color: b.color, fontWeight: '700', fontSize: 11, marginTop: 5 }}>{b.label}</Text>
                </TouchableOpacity>
              ))}
            </View>
          )}

          {pages.length > 0 && !result && !loading && (
            <PrimaryButton label={`Evaluate ${pages.length} Page${pages.length > 1 ? 's' : ''}`} icon="⚡" onPress={evaluate} />
          )}

          {loading && (
            <Panel style={{ alignItems: 'center', paddingVertical: 32 }}>
              <ActivityIndicator size="large" color={C.cyan} />
              <Text style={{ color: C.t1, marginTop: 14, fontSize: 14 }}>Processing {pages.length} page{pages.length > 1 ? 's' : ''}…</Text>
              <MonoText style={{ color: C.t2, fontSize: 10, marginTop: 6, letterSpacing: 0.8 }}>OCR → QUESTION DETECT → AI SCORE</MonoText>
            </Panel>
          )}

          {/* Result */}
          {result?.evaluation && (() => {
            const ev    = result.evaluation;
            const score = parseFloat(ev.final_score);
            const max   = parseFloat(ev.total_marks || 10);
            const pct   = score / max;
            const color = pct >= 0.8 ? C.green : pct >= 0.6 ? C.amber : C.rose;
            return (
              <View>
                {/* Score ring */}
                <Panel style={{ alignItems: 'center', paddingVertical: 28, marginBottom: 12 }} accentColor={color}>
                  <View style={{ width: 100, height: 100, borderRadius: 50, backgroundColor: color + '15', borderWidth: 2, borderColor: color + '60', justifyContent: 'center', alignItems: 'center', marginBottom: 14 }}>
                    <MonoText style={{ color, fontSize: 32, fontWeight: '800' }}>{score.toFixed(1)}</MonoText>
                    <MonoText style={{ color: color + '80', fontSize: 11 }}>/ {max}</MonoText>
                  </View>
                  <Text style={{ color: C.t0, fontSize: 18, fontWeight: '800' }}>Total Score</Text>
                  <MonoText style={{ color: C.t2, fontSize: 10, marginTop: 4, letterSpacing: 0.5 }}>
                    {ev.attempted || 0}/{ev.total_questions || 1} QUESTIONS · {result.num_pages || 1} PAGE{result.num_pages > 1 ? 'S' : ''}
                  </MonoText>

                  {/* Component breakdown */}
                  <View style={{ flexDirection: 'row', marginTop: 20, paddingTop: 18, borderTopWidth: 1, borderColor: C.border, width: '100%', justifyContent: 'space-around' }}>
                    {[['Semantic', ev.semantic_score, C.violet], ['Coverage', ev.coverage_score, C.cyan], ['Keywords', ev.keyword_score, C.amber]].map(([lbl, val, col]) => (
                      <View key={lbl} style={{ alignItems: 'center' }}>
                        <MonoText style={{ color: col, fontSize: 16, fontWeight: '700' }}>{parseFloat(val || 0).toFixed(1)}</MonoText>
                        <MonoText style={{ color: C.t2, fontSize: 9, marginTop: 3, letterSpacing: 0.8, textTransform: 'uppercase' }}>{lbl}</MonoText>
                      </View>
                    ))}
                  </View>
                </Panel>

                {/* Per-question breakdown */}
                {ev.questions && Object.keys(ev.questions).length > 0 && (
                  <Panel style={{ marginBottom: 12 }}>
                    <MonoText style={{ color: C.t2, fontSize: 9, letterSpacing: 1.4, marginBottom: 14, textTransform: 'uppercase' }}>Question Breakdown</MonoText>
                    {Object.entries(ev.questions).map(([qNum, qData]) => {
                      if (!qData) return null;
                      const qs = parseFloat(qData.earned_marks || 0);
                      const qm = parseFloat(qData.max_marks || 1);
                      const qc = qs / qm >= 0.75 ? C.green : qs / qm >= 0.5 ? C.amber : C.rose;
                      return (
                        <View key={qNum} style={{ marginBottom: 14 }}>
                          <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: 6 }}>
                            <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
                              <View style={{ width: 26, height: 26, borderRadius: 6, backgroundColor: qc + '15', borderWidth: 1, borderColor: qc + '40', alignItems: 'center', justifyContent: 'center' }}>
                                <MonoText style={{ color: qc, fontSize: 10, fontWeight: '700' }}>Q{qNum}</MonoText>
                              </View>
                              <Text style={{ color: C.t1, fontSize: 12 }}>{qData.attempted === false ? 'Not attempted' : 'Answered'}</Text>
                            </View>
                            <MonoText style={{ color: qc, fontSize: 13, fontWeight: '700' }}>{qs.toFixed(1)} / {qm}</MonoText>
                          </View>
                          <ProgressBar value={qs} max={qm} color={qc} />
                          {qData.feedback && <Text style={{ color: C.t2, fontSize: 10, marginTop: 5, fontStyle: 'italic' }}>{qData.feedback}</Text>}
                        </View>
                      );
                    })}
                  </Panel>
                )}

                {ev.feedback && (
                  <Panel style={{ marginBottom: 12 }}>
                    <MonoText style={{ color: C.t2, fontSize: 9, letterSpacing: 1.4, marginBottom: 8, textTransform: 'uppercase' }}>Feedback</MonoText>
                    <Text style={{ color: C.t1, fontSize: 13, lineHeight: 22, fontStyle: 'italic' }}>"{ev.feedback}"</Text>
                  </Panel>
                )}

                <PrimaryButton label="Save Grade & Close" icon="✓" onPress={() => { reset(); onClose(); }} color={C.green} />
              </View>
            );
          })()}
        </ScrollView>
      </SafeAreaView>
    </Modal>
  );
}

// ─────────────────────────────────────────────────────────────────────
// RAG: AI MODEL ANSWER GENERATOR MODAL 
// ─────────────────────────────────────────────────────────────────────
function UploadModelAnswerModal({ visible, subject, teacher, onClose, onSuccess }) {
  const [notesFile, setNotesFile] = useState(null);
  const [examFile, setExamFile]   = useState(null);
  const [loading, setLoading]     = useState(false);
  const [result, setResult]       = useState(null);

  const pickFile = async (type) => {
    try {
      const DocumentPicker = require('expo-document-picker');
      const r = await DocumentPicker.getDocumentAsync({ type: ['application/pdf'], copyToCacheDirectory: true });
      if (!r.canceled && r.assets?.[0]) {
        if (type === 'notes') setNotesFile(r.assets[0]);
        else setExamFile(r.assets[0]);
        setResult(null);
      }
    } catch { Alert.alert('Error', 'expo-document-picker is required.'); }
  };

  const upload = async () => {
    if (!notesFile || !examFile) return;
    setLoading(true);
    try {
      const fd = new FormData();
      fd.append('notes_pdf',      { uri: notesFile.uri, name: notesFile.name, type: 'application/pdf' });
      fd.append('question_paper', { uri: examFile.uri, name: examFile.name, type: 'application/pdf' });
      fd.append('subject_id',     String(subject.id));
      fd.append('teacher_id',     String(teacher.id));

      const res  = await fetch(`${BASE_URL}/teacher/generate_model_answer`, { method: 'POST', headers: { 'Content-Type': 'multipart/form-data' }, body: fd });
      const data = await res.json();
      if (res.ok && data.success) { setResult(data); onSuccess && onSuccess(subject, data); }
      else Alert.alert('Generation failed', data.error || 'Unknown error.');
    } catch {
      Alert.alert('Error', 'Could not connect to the backend server.');
    } finally { setLoading(false); }
  };

  const reset = () => { setNotesFile(null); setExamFile(null); setResult(null); };
  const isReady = notesFile && examFile;

  return (
    <Sheet visible={visible} title={`AI Answer Key — ${subject?.code || ''}`} onClose={() => { reset(); onClose(); }}>
      {!result ? (
        <>
          <Text style={{ color: C.t1, fontSize: 13, lineHeight: 20, marginBottom: 18 }}>
            Upload the course syllabus and blank exam paper. The AI will autonomously generate the grading key.
          </Text>

          {/* NOTES PICKER */}
          {notesFile ? (
            <View style={{ backgroundColor: C.cyanDim, borderRadius: 12, padding: 14, borderWidth: 1, borderColor: C.borderB, marginBottom: 12, flexDirection: 'row', alignItems: 'center' }}>
              <Text style={{ fontSize: 26, marginRight: 12 }}>📚</Text>
              <View style={{ flex: 1 }}>
                <Text style={{ color: C.cyan, fontWeight: '700', fontSize: 13 }} numberOfLines={1}>{notesFile.name}</Text>
                <MonoText style={{ color: C.cyan + '90', fontSize: 9, marginTop: 4, letterSpacing: 0.4 }}>MODULE NOTES LOADED</MonoText>
              </View>
              <TouchableOpacity onPress={() => setNotesFile(null)}><Text style={{ color: C.rose, fontSize: 22 }}>×</Text></TouchableOpacity>
            </View>
          ) : (
            <TouchableOpacity style={{ backgroundColor: C.bg2, borderRadius: 12, borderWidth: 1, borderColor: C.border, borderStyle: 'dashed', paddingVertical: 20, alignItems: 'center', marginBottom: 12 }} onPress={() => pickFile('notes')}>
              <Text style={{ fontSize: 24, marginBottom: 8 }}>📚</Text>
              <Text style={{ color: C.t0, fontWeight: '700', fontSize: 13 }}>1. Upload Module Notes (PDF)</Text>
            </TouchableOpacity>
          )}

          {/* EXAM PICKER */}
          {examFile ? (
            <View style={{ backgroundColor: C.violetDim, borderRadius: 12, padding: 14, borderWidth: 1, borderColor: C.violet + '50', marginBottom: 20, flexDirection: 'row', alignItems: 'center' }}>
              <Text style={{ fontSize: 26, marginRight: 12 }}>📝</Text>
              <View style={{ flex: 1 }}>
                <Text style={{ color: C.violet, fontWeight: '700', fontSize: 13 }} numberOfLines={1}>{examFile.name}</Text>
                <MonoText style={{ color: C.violet + '90', fontSize: 9, marginTop: 4, letterSpacing: 0.4 }}>QUESTION PAPER LOADED</MonoText>
              </View>
              <TouchableOpacity onPress={() => setExamFile(null)}><Text style={{ color: C.rose, fontSize: 22 }}>×</Text></TouchableOpacity>
            </View>
          ) : (
            <TouchableOpacity style={{ backgroundColor: C.bg2, borderRadius: 12, borderWidth: 1, borderColor: C.border, borderStyle: 'dashed', paddingVertical: 20, alignItems: 'center', marginBottom: 20 }} onPress={() => pickFile('exam')}>
              <Text style={{ fontSize: 24, marginBottom: 8 }}>📝</Text>
              <Text style={{ color: C.t0, fontWeight: '700', fontSize: 13 }}>2. Upload Question Paper (PDF)</Text>
            </TouchableOpacity>
          )}

          {loading
            ? <View style={{ alignItems: 'center', paddingVertical: 20 }}><ActivityIndicator color={C.cyan} size="large" /><Text style={{ color: C.cyan, marginTop: 14, fontWeight: '800' }}>AI Generating Answer Key…</Text></View>
            : <PrimaryButton label={isReady ? 'Generate AI Answer Key' : 'Select Both Files'} icon={isReady ? "✨" : ""} onPress={isReady ? upload : null} color={isReady ? C.cyan : C.t2} />
          }
        </>
      ) : (
        <View style={{ alignItems: 'center', paddingVertical: 24 }}>
          <View style={{ width: 60, height: 60, borderRadius: 30, backgroundColor: C.greenDim, borderWidth: 1, borderColor: C.green + '50', justifyContent: 'center', alignItems: 'center', marginBottom: 14 }}>
            <Text style={{ color: C.green, fontSize: 24, fontWeight: '800' }}>✓</Text>
          </View>
          <Text style={{ color: C.green, fontSize: 19, fontWeight: '800', marginBottom: 8 }}>AI Key Generated</Text>
          <Text style={{ color: C.t1, fontSize: 13, textAlign: 'center', marginBottom: 22 }}>{result.message}</Text>
          
          <View style={{ flexDirection: 'row', gap: 12, marginBottom: 22, width: '100%' }}>
            <Panel style={{ flex: 1, alignItems: 'center', paddingVertical: 16 }} accentColor={C.green}>
              <MonoText style={{ color: C.green, fontSize: 26, fontWeight: '800' }}>{result.num_questions}</MonoText>
              <MonoText style={{ color: C.t2, fontSize: 9, marginTop: 4, letterSpacing: 0.8 }}>QUESTIONS</MonoText>
            </Panel>
            <Panel style={{ flex: 1, alignItems: 'center', paddingVertical: 16 }} accentColor={C.cyan}>
              <MonoText style={{ color: C.cyan, fontSize: 26, fontWeight: '800' }}>{result.total_marks}</MonoText>
              <MonoText style={{ color: C.t2, fontSize: 9, marginTop: 4, letterSpacing: 0.8 }}>TOTAL MARKS</MonoText>
            </Panel>
          </View>
          <PrimaryButton label="Done" onPress={() => { reset(); onClose(); }} color={C.green} style={{ width: '100%' }} />
        </View>
      )}
    </Sheet>
  );
}

// ─────────────────────────────────────────────────────────────────────
// TEACHER DASHBOARD
// ─────────────────────────────────────────────────────────────────────
function TeacherDashboard({ user, onLogout }) {
  const [tab, setTab]             = useState('students');
  const [students, setStudents]   = useState([]);
  const [subjects, setSubjects]   = useState([]);
  const [activeSubject, setActiveSubject] = useState(null);
  const [scanStudent, setScanStudent]     = useState(null);
  const [uploadSubject, setUploadSubject] = useState(null);
  const [search, setSearch]       = useState('');

  const load = useCallback(async () => {
    try {
      const d = await api('/teacher/students', { method: 'POST', body: JSON.stringify({ teacher_id: user.id }) });
      if (d.success) {
        setStudents(d.students || []);
        setSubjects(d.subjects || []);
        if (!activeSubject && d.subjects?.length) setActiveSubject(d.subjects[0].id);
      }
    } catch {
      const sub = [{ id: 1, name: 'Digital Image Processing', code: 'DIP101', total_marks: 10 }];
      setSubjects(sub); setActiveSubject(1);
      setStudents([
        { id: 1, username: 'student1', name: 'Arjun Sharma',  subject: 'Digital Image Processing', subject_id: 1, score: 8.4, feedback: 'Great work.', graded: true,  avatar: 'AS', max_marks: 10 },
        { id: 2, username: 'student2', name: 'Priya Nair',    subject: 'Digital Image Processing', subject_id: 1, score: 6.2, feedback: 'Needs work.',  graded: true,  avatar: 'PN', max_marks: 10 },
        { id: 3, username: 'student3', name: 'Rohit Menon',   subject: 'Digital Image Processing', subject_id: 1, score: null, feedback: null,          graded: false, avatar: 'RM', max_marks: 10 },
        { id: 4, username: 'student4', name: 'Sneha Pillai',  subject: 'Digital Image Processing', subject_id: 1, score: 9.1, feedback: 'Excellent.',   graded: true,  avatar: 'SP', max_marks: 10 },
        { id: 5, username: 'student5', name: 'Kiran Varma',   subject: 'Digital Image Processing', subject_id: 1, score: null, feedback: null,          graded: false, avatar: 'KV', max_marks: 10 },
      ]);
    }
  }, [user.id]);

  useEffect(() => { load(); }, [load]);

  const handleResult = (student, data) => {
    const score = parseFloat(data?.evaluation?.final_score || 0);
    const feedback = data?.evaluation?.feedback || '';
    setStudents(prev => prev.map(s =>
      (s.id === student.id && s.subject_id === student.subject_id)
        ? { ...s, score, feedback, graded: true }
        : s
    ));
  };

  const filtered = students.filter(s =>
    s.subject_id === activeSubject &&
    s.name.toLowerCase().includes(search.toLowerCase())
  );
  const graded  = filtered.filter(s => s.graded);
  const pending = filtered.filter(s => !s.graded);
  const avg     = graded.length
    ? (graded.reduce((a, s) => a + s.score, 0) / graded.length).toFixed(1)
    : '—';

  const avatarColor = (s) => {
    if (!s.graded) return C.amber;
    const p = s.score / (s.max_marks || 10);
    return p >= 0.8 ? C.green : p >= 0.6 ? C.amber : C.rose;
  };

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: C.bg0 }}>
      <StatusBar barStyle="light-content" backgroundColor={C.bg0} />
      <TopNav name={user.name || user.username} roleLabel="Teacher" roleColor={C.cyan} onLogout={onLogout} />

      {/* Subject pills */}
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ paddingHorizontal: 14, paddingVertical: 10, gap: 8 }}>
        {subjects.map(sub => (
          <TouchableOpacity key={sub.id}
            style={{ backgroundColor: activeSubject === sub.id ? C.cyan + '18' : C.bg2, borderRadius: 20, paddingHorizontal: 14, paddingVertical: 7, borderWidth: 1, borderColor: activeSubject === sub.id ? C.borderB : C.border }}
            onPress={() => setActiveSubject(sub.id)}>
            <Text style={{ color: activeSubject === sub.id ? C.cyan : C.t2, fontSize: 12, fontWeight: '700', letterSpacing: 0.3 }}>{sub.name}</Text>
          </TouchableOpacity>
        ))}
      </ScrollView>

      {/* AI Model Answer button */}
      {activeSubject && (
        <View style={{ paddingHorizontal: 14, paddingBottom: 10 }}>
          <TouchableOpacity
            style={{ backgroundColor: C.cyanDim, borderRadius: 10, paddingVertical: 12, alignItems: 'center', borderWidth: 1, borderColor: C.cyan + '40', borderStyle: 'dashed', flexDirection: 'row', justifyContent: 'center', gap: 8 }}
            onPress={() => setUploadSubject(subjects.find(s => s.id === activeSubject))}>
            <Text style={{ fontSize: 16 }}>✨</Text>
            <Text style={{ color: C.cyan, fontWeight: '800', fontSize: 13, letterSpacing: 0.5 }}>Generate AI Answer Key</Text>
          </TouchableOpacity>
        </View>
      )}

      <TabBar tabs={[['students', '◈  Students'], ['grades', '◎  Grades']]} active={tab} onChange={setTab} />

      {/* STUDENTS TAB */}
      {tab === 'students' && (
        <ScrollView contentContainerStyle={{ padding: 14 }}>
          {/* Stats */}
          <View style={{ flexDirection: 'row', gap: 8, marginBottom: 16 }}>
            <StatTile icon="◈" label="Total"   value={filtered.length} color={C.cyan}   />
            <StatTile icon="✓" label="Graded"  value={graded.length}   color={C.green}  />
            <StatTile icon="⏳" label="Pending" value={pending.length}  color={C.amber}  />
            <StatTile icon="~" label="Avg"      value={avg}             color={C.violet} />
          </View>

          {/* Search */}
          <View style={[SS.searchRow, { marginBottom: 14 }]}>
            <Text style={{ color: C.t2, marginRight: 8, fontSize: 14 }}>⌕</Text>
            <TextInput style={{ flex: 1, color: C.t0, fontSize: 13 }} placeholder="Search student…" placeholderTextColor={C.t2} value={search} onChangeText={setSearch} />
          </View>

          {/* Table header */}
          <View style={SS.tHead}>
            <Text style={[SS.tHCell, { flex: 2 }]}>Student</Text>
            <Text style={[SS.tHCell, { flex: 1, textAlign: 'center' }]}>Score</Text>
            <Text style={[SS.tHCell, { flex: 1, textAlign: 'center' }]}>Status</Text>
            <Text style={[SS.tHCell, { flex: 1, textAlign: 'center' }]}>Action</Text>
          </View>

          {filtered.length === 0 && (
            <Panel style={{ alignItems: 'center', paddingVertical: 32 }}>
              <Text style={{ color: C.t1, fontSize: 14 }}>No students found</Text>
            </Panel>
          )}

          {filtered.map(st => (
            <View key={`${st.id}-${st.subject_id}`} style={SS.tRow}>
              <View style={{ flex: 2, flexDirection: 'row', alignItems: 'center' }}>
                <Avatar initials={st.avatar} color={avatarColor(st)} size={34} />
                <Text style={{ color: C.t0, fontSize: 13, fontWeight: '600', marginLeft: 10, flex: 1 }} numberOfLines={1}>{st.name}</Text>
              </View>
              <View style={{ flex: 1, alignItems: 'center' }}>
                <ScoreBadge score={st.score} max={st.max_marks || 10} />
              </View>
              <View style={{ flex: 1, alignItems: 'center' }}>
                <View style={{ flexDirection: 'row', alignItems: 'center', gap: 4, backgroundColor: (st.graded ? C.green : C.amber) + '12', borderRadius: 20, paddingHorizontal: 8, paddingVertical: 3, borderWidth: 1, borderColor: (st.graded ? C.green : C.amber) + '35' }}>
                  <View style={{ width: 4, height: 4, borderRadius: 2, backgroundColor: st.graded ? C.green : C.amber }} />
                  <MonoText style={{ color: st.graded ? C.green : C.amber, fontSize: 9, fontWeight: '700', letterSpacing: 0.5 }}>
                    {st.graded ? 'GRADED' : 'PENDING'}
                  </MonoText>
                </View>
              </View>
              <View style={{ flex: 1, alignItems: 'center' }}>
                <TouchableOpacity style={SS.scanBtn} onPress={() => setScanStudent(st)}>
                  <MonoText style={{ color: C.cyan, fontSize: 9, letterSpacing: 0.5 }}>◉ SCAN</MonoText>
                </TouchableOpacity>
              </View>
            </View>
          ))}
        </ScrollView>
      )}

      {/* GRADES TAB */}
      {tab === 'grades' && (
        <ScrollView contentContainerStyle={{ padding: 14 }}>
          <SectionTitle title="Grade Overview" sub={`${graded.length} GRADED SUBMISSIONS`} />
          {graded.length === 0 && (
            <Panel style={{ alignItems: 'center', paddingVertical: 32 }}>
              <Text style={{ fontSize: 32, marginBottom: 10 }}>📋</Text>
              <Text style={{ color: C.t1, fontSize: 14 }}>No grades yet</Text>
              <MonoText style={{ color: C.t2, fontSize: 10, marginTop: 4, letterSpacing: 0.5 }}>SCAN ANSWER SHEETS TO START</MonoText>
            </Panel>
          )}
          {graded.map((st, i) => (
            <Panel key={i} style={{ marginBottom: 10 }}>
              <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' }}>
                <View style={{ flexDirection: 'row', alignItems: 'center', flex: 1 }}>
                  <Avatar initials={st.avatar} color={avatarColor(st)} size={40} />
                  <View style={{ marginLeft: 12, flex: 1 }}>
                    <Text style={{ color: C.t0, fontSize: 14, fontWeight: '700' }}>{st.name}</Text>
                    <MonoText style={{ color: C.t2, fontSize: 10, marginTop: 2, letterSpacing: 0.3 }}>{st.subject?.toUpperCase()}</MonoText>
                  </View>
                </View>
                <ScoreBadge score={st.score} max={st.max_marks || 10} />
              </View>
              {st.feedback && (
                <View style={{ marginTop: 12, paddingTop: 12, borderTopWidth: 1, borderColor: C.border }}>
                  <Text style={{ color: C.t1, fontSize: 12, fontStyle: 'italic', lineHeight: 20 }}>"{st.feedback}"</Text>
                </View>
              )}
              <ProgressBar value={st.score} max={st.max_marks || 10} />
            </Panel>
          ))}
        </ScrollView>
      )}

      <ScanModal visible={!!scanStudent} student={scanStudent} teacher={user} onClose={() => setScanStudent(null)} onResult={handleResult} />
      <UploadModelAnswerModal visible={!!uploadSubject} subject={uploadSubject} teacher={user} onClose={() => setUploadSubject(null)} onSuccess={() => load()} />
    </SafeAreaView>
  );
}

// ─────────────────────────────────────────────────────────────────────
// STUDENT DASHBOARD
// ─────────────────────────────────────────────────────────────────────
function StudentDashboard({ user, onLogout }) {
  const [grades, setGrades] = useState([]);
  const [tab, setTab]       = useState('grades');

  useEffect(() => {
    api('/get_grades', { method: 'POST', body: JSON.stringify({ username: user.username }) })
      .then(d => d.success && d.grades?.length && setGrades(d.grades))
      .catch(() => setGrades([
        { subject: 'Digital Image Processing', code: 'DIP101', score: 8.4, max_score: 10, feedback: 'Great understanding.', created: '2025-01-15', teacher: 'Prof. Vivek' },
        { subject: 'Machine Learning',          code: 'ML201',  score: 7.8, max_score: 10, feedback: 'Good algorithms.',     created: '2025-01-10', teacher: 'Prof. Meera' },
        { subject: 'Computer Networks',         code: 'CN301',  score: 9.0, max_score: 10, feedback: 'Excellent.',           created: '2025-01-05', teacher: 'Prof. Rahul' },
        { subject: 'Operating Systems',         code: 'OS401',  score: 6.5, max_score: 10, feedback: 'Review scheduling.',   created: '2024-12-20', teacher: 'Prof. Anita' },
      ]));
  }, [user.username]);

  const avg  = grades.length ? (grades.reduce((a, g) => a + g.score, 0) / grades.length).toFixed(1) : '—';
  const best = grades.length ? Math.max(...grades.map(g => g.score)).toFixed(1) : '—';

  const gradeInfo = (score) => {
    const max = 10;
    const p = score / max;
    if (p >= 0.9) return { letter: 'A+', color: C.cyan };
    if (p >= 0.8) return { letter: 'A',  color: C.green };
    if (p >= 0.7) return { letter: 'B+', color: C.violet };
    if (p >= 0.6) return { letter: 'B',  color: C.amber };
    return             { letter: 'C',  color: C.rose };
  };

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: C.bg0 }}>
      <StatusBar barStyle="light-content" backgroundColor={C.bg0} />
      <TopNav name={user.name || user.username} roleLabel="Student" roleColor={C.green} onLogout={onLogout} />

      {/* Hero card */}
      <View style={{ paddingHorizontal: 14, paddingBottom: 12 }}>
        <Panel accentColor={C.cyan}>
          <View style={{ flexDirection: 'row', alignItems: 'center' }}>
            <View style={{ flex: 1 }}>
              <MonoText style={{ color: C.t2, fontSize: 9, letterSpacing: 1.4, marginBottom: 6, textTransform: 'uppercase' }}>Overall Average</MonoText>
              <MonoText style={{ color: C.cyan, fontSize: 44, fontWeight: '800', lineHeight: 50, letterSpacing: -2 }}>{avg}</MonoText>
              <MonoText style={{ color: C.t2, fontSize: 10, marginTop: 4, letterSpacing: 0.4 }}>{grades.length} SUBJECTS EVALUATED</MonoText>
              <View style={{ flexDirection: 'row', gap: 8, marginTop: 14 }}>
                <View style={{ backgroundColor: C.greenDim, borderRadius: 20, paddingHorizontal: 10, paddingVertical: 5, borderWidth: 1, borderColor: C.green + '40', flexDirection: 'row', alignItems: 'center', gap: 5 }}>
                  <View style={{ width: 5, height: 5, borderRadius: 3, backgroundColor: C.green }} />
                  <MonoText style={{ color: C.green, fontSize: 11, fontWeight: '700' }}>BEST  {best}</MonoText>
                </View>
              </View>
            </View>
            {/* Score ring */}
            <View style={{ width: 86, height: 86, borderRadius: 43, backgroundColor: C.cyanDim, borderWidth: 2, borderColor: C.borderB, justifyContent: 'center', alignItems: 'center' }}>
              <MonoText style={{ color: C.cyan, fontSize: 26, fontWeight: '800' }}>{avg}</MonoText>
              <MonoText style={{ color: C.t2, fontSize: 9, letterSpacing: 0.5 }}>/10</MonoText>
            </View>
          </View>
        </Panel>
      </View>

      <TabBar tabs={[['grades', '◎  Grades'], ['subjects', '⬡  Subjects']]} active={tab} onChange={setTab} />

      <ScrollView contentContainerStyle={{ padding: 14 }}>
        {tab === 'grades' && (
          <>
            <SectionTitle title="My Grades" sub="ALL EVALUATED ANSWER SHEETS" />
            {grades.map((g, i) => {
              const gi = gradeInfo(g.score);
              return (
                <Panel key={i} style={{ marginBottom: 12 }}>
                  <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'flex-start' }}>
                    <View style={{ flex: 1, marginRight: 12 }}>
                      <Text style={{ color: C.t0, fontSize: 14, fontWeight: '700' }}>{g.subject}</Text>
                      <MonoText style={{ color: C.t2, fontSize: 10, marginTop: 3, letterSpacing: 0.3 }}>
                        {g.teacher?.toUpperCase()}  ·  {g.created}
                      </MonoText>
                    </View>
                    <View style={{ alignItems: 'center' }}>
                      <View style={{ width: 42, height: 42, borderRadius: 10, borderWidth: 1.5, borderColor: gi.color + '60', justifyContent: 'center', alignItems: 'center', backgroundColor: gi.color + '12' }}>
                        <MonoText style={{ color: gi.color, fontSize: 14, fontWeight: '800' }}>{gi.letter}</MonoText>
                      </View>
                      <MonoText style={{ color: C.t2, fontSize: 9, marginTop: 4, letterSpacing: 0.3 }}>{g.score}/{g.max_score || 10}</MonoText>
                    </View>
                  </View>
                  <ProgressBar value={g.score} max={g.max_score || 10} />
                  {g.feedback && <Text style={{ color: C.t1, fontSize: 12, marginTop: 10, fontStyle: 'italic', lineHeight: 20 }}>"{g.feedback}"</Text>}

                  {/* Question breakdown if available */}
                  {g.question_breakdown && Object.keys(g.question_breakdown).length > 0 && (
                    <View style={{ marginTop: 12, paddingTop: 12, borderTopWidth: 1, borderColor: C.border }}>
                      <MonoText style={{ color: C.t2, fontSize: 9, letterSpacing: 1.2, marginBottom: 8, textTransform: 'uppercase' }}>Question Breakdown</MonoText>
                      {Object.entries(g.question_breakdown).slice(0, 3).map(([qn, qd]) => (
                        <View key={qn} style={{ flexDirection: 'row', alignItems: 'center', gap: 8, marginBottom: 5 }}>
                          <MonoText style={{ color: C.t2, fontSize: 9, width: 22 }}>Q{qn}</MonoText>
                          <View style={{ flex: 1, height: 2, backgroundColor: 'rgba(255,255,255,0.05)', borderRadius: 1, overflow: 'hidden' }}>
                            <View style={{ width: `${((qd.earned_marks || 0) / (qd.max_marks || 1)) * 100}%`, height: '100%', backgroundColor: C.cyan + '80', borderRadius: 1 }} />
                          </View>
                          <MonoText style={{ color: C.t2, fontSize: 9 }}>{parseFloat(qd.earned_marks || 0).toFixed(1)}/{qd.max_marks}</MonoText>
                        </View>
                      ))}
                    </View>
                  )}
                </Panel>
              );
            })}
          </>
        )}

        {tab === 'subjects' && (
          <>
            <SectionTitle title="Subject Performance" sub="GRADE BREAKDOWN BY SUBJECT" />
            {grades.map((g, i) => {
              const gi = gradeInfo(g.score);
              return (
                <Panel key={i} style={{ flexDirection: 'row', alignItems: 'center', marginBottom: 10 }}>
                  <View style={{ width: 48, height: 48, borderRadius: 12, backgroundColor: gi.color + '12', borderWidth: 1, borderColor: gi.color + '35', justifyContent: 'center', alignItems: 'center', marginRight: 14 }}>
                    <Text style={{ fontSize: 22 }}>📖</Text>
                  </View>
                  <View style={{ flex: 1 }}>
                    <Text style={{ color: C.t0, fontSize: 13, fontWeight: '700' }} numberOfLines={1}>{g.subject}</Text>
                    <MonoText style={{ color: C.t2, fontSize: 10, marginTop: 2, letterSpacing: 0.3 }}>{g.teacher?.toUpperCase()}</MonoText>
                    <ProgressBar value={g.score} max={g.max_score || 10} color={gi.color} />
                  </View>
                  <View style={{ alignItems: 'center', marginLeft: 14 }}>
                    <MonoText style={{ color: gi.color, fontSize: 20, fontWeight: '800' }}>{gi.letter}</MonoText>
                    <MonoText style={{ color: C.t2, fontSize: 10, marginTop: 2 }}>{g.score}/{g.max_score || 10}</MonoText>
                  </View>
                </Panel>
              );
            })}
          </>
        )}
      </ScrollView>
    </SafeAreaView>
  );
}

// ─────────────────────────────────────────────────────────────────────
// ADMIN DASHBOARD
// ─────────────────────────────────────────────────────────────────────
function AdminDashboard({ user, onLogout }) {
  const [tab, setTab]             = useState('users');
  const [users, setUsers]       = useState([]);
  const [subjects, setSubjects] = useState([]);
  const [grades, setGrades]     = useState([]);

  const [addUserOpen, setAddUserOpen]     = useState(false);
  const [newUser, setNewUser]             = useState({ username: '', password: '', name: '', email: '', role: 'student' });
  const [addUserLoading, setAddUserLoading] = useState(false);

  const [addSubOpen, setAddSubOpen]       = useState(false);
  const [newSub, setNewSub]               = useState({ name: '', code: '' });
  const [addSubLoading, setAddSubLoading] = useState(false);

  const [assignOpen, setAssignOpen]         = useState(false);
  const [assignSubject, setAssignSubject]   = useState(null);
  const [assignTeacherId, setAssignTeacherId] = useState('');

  const [search, setSearch]         = useState('');
  const [filterRole, setFilterRole] = useState('all');

  const ROLE_COLOR = { admin: C.indigo, teacher: C.cyan, student: C.green };

  const loadAll = useCallback(async () => {
    try {
      const [ud, sd, gd] = await Promise.all([api('/admin/users'), api('/admin/subjects'), api('/admin/grades')]);
      if (ud.success) setUsers(ud.users);
      if (sd.success) setSubjects(sd.subjects);
      if (gd.success) setGrades(gd.grades);
    } catch {
      setUsers([
        { id: 1, username: 'admin1',   name: 'Administrator', role: 'admin',   email: 'admin@school.edu',   created: '2025-01-01' },
        { id: 2, username: 'teacher1', name: 'Prof. Vivek',   role: 'teacher', email: 'vivek@school.edu',   created: '2025-01-02' },
        { id: 3, username: 'teacher2', name: 'Prof. Meera',   role: 'teacher', email: 'meera@school.edu',   created: '2025-01-02' },
        { id: 4, username: 'student1', name: 'Arjun Sharma',  role: 'student', email: 'arjun@school.edu',   created: '2025-01-03' },
        { id: 5, username: 'student2', name: 'Priya Nair',    role: 'student', email: 'priya@school.edu',   created: '2025-01-03' },
        { id: 6, username: 'student3', name: 'Rohit Menon',   role: 'student', email: 'rohit@school.edu',   created: '2025-01-03' },
      ]);
      setSubjects([
        { id: 1, name: 'Digital Image Processing', code: 'DIP101', teachers: [{ id: 2, name: 'Prof. Vivek' }] },
        { id: 2, name: 'Machine Learning',          code: 'ML201',  teachers: [{ id: 3, name: 'Prof. Meera' }] },
        { id: 3, name: 'Computer Networks',         code: 'CN301',  teachers: [] },
        { id: 4, name: 'Operating Systems',         code: 'OS401',  teachers: [] },
      ]);
    }
  }, []);

  useEffect(() => { loadAll(); }, [loadAll]);

  const addUser = async () => {
    if (!newUser.username || !newUser.password || !newUser.name) { Alert.alert('Missing', 'Username, password and name required.'); return; }
    setAddUserLoading(true);
    try {
      const d = await api('/admin/add_user', { method: 'POST', body: JSON.stringify(newUser) });
      if (d.success) { Alert.alert('✓ Created', `"${newUser.username}" added.`); setNewUser({ username: '', password: '', name: '', email: '', role: 'student' }); setAddUserOpen(false); loadAll(); }
      else Alert.alert('Error', d.error);
    } catch {
      setUsers(prev => [...prev, { id: Date.now(), ...newUser, created: new Date().toISOString() }]);
      Alert.alert('✓ Created', `"${newUser.username}" added (demo).`);
      setNewUser({ username: '', password: '', name: '', email: '', role: 'student' }); setAddUserOpen(false);
    } finally { setAddUserLoading(false); }
  };

  const deleteUser = (u) => {
    Alert.alert('Delete User', `Remove "${u.name}"?`, [
      { text: 'Cancel', style: 'cancel' },
      { text: 'Delete', style: 'destructive', onPress: async () => {
        try { await api('/admin/delete_user', { method: 'POST', body: JSON.stringify({ user_id: u.id }) }); } catch {}
        setUsers(prev => prev.filter(x => x.id !== u.id));
      }},
    ]);
  };

  const addSubject = async () => {
    if (!newSub.name || !newSub.code) { Alert.alert('', 'Name and code required.'); return; }
    setAddSubLoading(true);
    try {
      const d = await api('/admin/add_subject', { method: 'POST', body: JSON.stringify(newSub) });
      if (d.success) { setSubjects(prev => [...prev, { id: d.id, ...newSub, teachers: [] }]); setNewSub({ name: '', code: '' }); setAddSubOpen(false); }
      else Alert.alert('Error', d.error);
    } catch { setSubjects(prev => [...prev, { id: Date.now(), ...newSub, teachers: [] }]); setNewSub({ name: '', code: '' }); setAddSubOpen(false); }
    finally { setAddSubLoading(false); }
  };

  const assignTeacher = async () => {
    if (!assignTeacherId || !assignSubject) return;
    try { await api('/admin/assign_teacher', { method: 'POST', body: JSON.stringify({ teacher_id: parseInt(assignTeacherId), subject_id: assignSubject.id }) }); } catch {}
    const teacher = users.find(u => u.id === parseInt(assignTeacherId));
    if (teacher) setSubjects(prev => prev.map(s => s.id === assignSubject.id ? { ...s, teachers: [...(s.teachers || []).filter(t => t.id !== teacher.id), { id: teacher.id, name: teacher.name }] } : s));
    setAssignOpen(false); setAssignTeacherId('');
  };

  const unassignTeacher = async (subjectId, teacherId) => {
    try { await api('/admin/unassign_teacher', { method: 'POST', body: JSON.stringify({ teacher_id: teacherId, subject_id: subjectId }) }); } catch {}
    setSubjects(prev => prev.map(s => s.id === subjectId ? { ...s, teachers: s.teachers.filter(t => t.id !== teacherId) } : s));
  };

  const teachers  = users.filter(u => u.role === 'teacher');
  const counts    = { admin: users.filter(u => u.role === 'admin').length, teacher: users.filter(u => u.role === 'teacher').length, student: users.filter(u => u.role === 'student').length };
  const filtered  = users.filter(u => (filterRole === 'all' || u.role === filterRole) && u.name.toLowerCase().includes(search.toLowerCase()));

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: C.bg0 }}>
      <StatusBar barStyle="light-content" backgroundColor={C.bg0} />
      <TopNav name={user.name || user.username} roleLabel="Admin" roleColor={C.indigo} onLogout={onLogout} />
      <TabBar tabs={[['users', '◈ Users'], ['subjects', '⬡ Subjects'], ['grades', '◎ Grades']]} active={tab} onChange={setTab} />

      {/* USERS TAB */}
      {tab === 'users' && (
        <ScrollView contentContainerStyle={{ padding: 14 }}>
          <View style={{ flexDirection: 'row', gap: 8, marginBottom: 16 }}>
            <StatTile icon="A" label="Admins"   value={counts.admin}   color={C.indigo} />
            <StatTile icon="T" label="Teachers" value={counts.teacher} color={C.cyan}   />
            <StatTile icon="S" label="Students" value={counts.student} color={C.green}  />
          </View>

          <SectionTitle title="All Users" sub={`${users.length} REGISTERED`}
            right={
              <TouchableOpacity style={[SS.addBtn, { borderColor: C.cyan + '40' }]} onPress={() => setAddUserOpen(true)}>
                <Text style={{ color: C.cyan, fontWeight: '800', fontSize: 12 }}>+ Add User</Text>
              </TouchableOpacity>
            }
          />

          {/* Role filter */}
          <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 8, marginBottom: 12 }}>
            {['all', 'admin', 'teacher', 'student'].map(r => (
              <TouchableOpacity key={r}
                style={{ backgroundColor: filterRole === r ? C.cyan + '18' : C.bg2, borderRadius: 20, paddingHorizontal: 14, paddingVertical: 6, borderWidth: 1, borderColor: filterRole === r ? C.borderB : C.border }}
                onPress={() => setFilterRole(r)}>
                <MonoText style={{ color: filterRole === r ? C.cyan : C.t2, fontSize: 11, fontWeight: '700', letterSpacing: 0.5, textTransform: 'capitalize' }}>{r}</MonoText>
              </TouchableOpacity>
            ))}
          </ScrollView>

          <View style={[SS.searchRow, { marginBottom: 14 }]}>
            <Text style={{ color: C.t2, marginRight: 8, fontSize: 14 }}>⌕</Text>
            <TextInput style={{ flex: 1, color: C.t0, fontSize: 13 }} placeholder="Search by name…" placeholderTextColor={C.t2} value={search} onChangeText={setSearch} />
          </View>

          {filtered.map(u => (
            <Panel key={u.id} style={{ marginBottom: 8, flexDirection: 'row', alignItems: 'center' }}>
              <Avatar initials={u.name.split(' ').map(w => w[0]).join('').slice(0, 2).toUpperCase()} color={ROLE_COLOR[u.role] || C.cyan} size={40} />
              <View style={{ flex: 1, marginLeft: 12 }}>
                <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
                  <Text style={{ color: C.t0, fontSize: 13, fontWeight: '700' }}>{u.name}</Text>
                  <Tag label={u.role} color={ROLE_COLOR[u.role] || C.cyan} />
                </View>
                <MonoText style={{ color: C.t2, fontSize: 10, marginTop: 2, letterSpacing: 0.3 }}>@{u.username}  ·  {u.email || 'no email'}</MonoText>
              </View>
              {u.role !== 'admin' && (
                <TouchableOpacity onPress={() => deleteUser(u)} style={{ backgroundColor: C.roseDim, borderRadius: 8, padding: 8, borderWidth: 1, borderColor: C.rose + '30' }}>
                  <Text style={{ fontSize: 14 }}>🗑</Text>
                </TouchableOpacity>
              )}
            </Panel>
          ))}
        </ScrollView>
      )}

      {/* SUBJECTS TAB */}
      {tab === 'subjects' && (
        <ScrollView contentContainerStyle={{ padding: 14 }}>
          <SectionTitle title="Subjects" sub={`${subjects.length} SUBJECTS`}
            right={
              <TouchableOpacity style={[SS.addBtn, { borderColor: C.green + '40' }]} onPress={() => setAddSubOpen(true)}>
                <Text style={{ color: C.green, fontWeight: '800', fontSize: 12 }}>+ Add Subject</Text>
              </TouchableOpacity>
            }
          />
          {subjects.map(sub => (
            <Panel key={sub.id} style={{ marginBottom: 12 }} accentColor={C.cyan}>
              <View style={{ flexDirection: 'row', alignItems: 'flex-start', justifyContent: 'space-between', marginBottom: 12 }}>
                <View style={{ flex: 1 }}>
                  <Text style={{ color: C.t0, fontSize: 14, fontWeight: '700' }}>{sub.name}</Text>
                  <MonoText style={{ color: C.t2, fontSize: 10, marginTop: 3, letterSpacing: 0.4 }}>CODE: {sub.code}</MonoText>
                </View>
                <TouchableOpacity
                  style={{ backgroundColor: C.cyanDim, borderRadius: 8, paddingHorizontal: 10, paddingVertical: 6, borderWidth: 1, borderColor: C.borderB }}
                  onPress={() => { setAssignSubject(sub); setAssignOpen(true); }}>
                  <MonoText style={{ color: C.cyan, fontSize: 10, fontWeight: '700', letterSpacing: 0.5 }}>+ ASSIGN TEACHER</MonoText>
                </TouchableOpacity>
              </View>
              <View style={{ height: 1, backgroundColor: C.border, marginBottom: 12 }} />
              {(!sub.teachers || sub.teachers.length === 0)
                ? <MonoText style={{ color: C.t2, fontSize: 11, fontStyle: 'italic' }}>No teachers assigned</MonoText>
                : sub.teachers.map(t => (
                  <View key={t.id} style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: 8 }}>
                    <View style={{ flexDirection: 'row', alignItems: 'center' }}>
                      <Avatar initials={t.name.split(' ').map(w => w[0]).join('').slice(0, 2).toUpperCase()} color={C.cyan} size={30} />
                      <Text style={{ color: C.t0, fontSize: 13, fontWeight: '600', marginLeft: 10 }}>{t.name}</Text>
                    </View>
                    <TouchableOpacity onPress={() => unassignTeacher(sub.id, t.id)} style={{ backgroundColor: C.roseDim, borderRadius: 8, paddingHorizontal: 10, paddingVertical: 5, borderWidth: 1, borderColor: C.rose + '30' }}>
                      <MonoText style={{ color: C.rose, fontSize: 10, fontWeight: '700', letterSpacing: 0.4 }}>UNASSIGN</MonoText>
                    </TouchableOpacity>
                  </View>
                ))
              }
            </Panel>
          ))}
        </ScrollView>
      )}

      {/* GRADES TAB */}
      {tab === 'grades' && (
        <ScrollView contentContainerStyle={{ padding: 14 }}>
          <SectionTitle title="All Grades" sub={`${grades.length} TOTAL EVALUATIONS`} />
          {grades.length === 0 && (
            <Panel style={{ alignItems: 'center', paddingVertical: 32 }}>
              <Text style={{ color: C.t1, fontSize: 14 }}>No grades recorded yet</Text>
            </Panel>
          )}
          {grades.map((g, i) => {
            const pct   = (g.score || 0) / (g.max_score || 10);
            const color = pct >= 0.8 ? C.green : pct >= 0.6 ? C.amber : C.rose;
            return (
              <Panel key={i} style={{ marginBottom: 10 }}>
                <View style={{ flexDirection: 'row', alignItems: 'flex-start', justifyContent: 'space-between' }}>
                  <View style={{ flex: 1 }}>
                    <Text style={{ color: C.t0, fontSize: 13, fontWeight: '700' }}>{g.student_name}</Text>
                    <MonoText style={{ color: C.t2, fontSize: 10, marginTop: 2, letterSpacing: 0.3 }}>
                      {g.subject_name?.toUpperCase()}  ·  {g.teacher_name || 'UNKNOWN'}
                    </MonoText>
                    <MonoText style={{ color: C.t2, fontSize: 9, marginTop: 2, letterSpacing: 0.2 }}>{g.created}</MonoText>
                  </View>
                  <ScoreBadge score={g.score} max={g.max_score || 10} />
                </View>
                {g.feedback && (
                  <View style={{ marginTop: 10, paddingTop: 10, borderTopWidth: 1, borderColor: C.border }}>
                    <Text style={{ color: C.t1, fontSize: 12, fontStyle: 'italic' }}>"{g.feedback}"</Text>
                  </View>
                )}
                <ProgressBar value={g.score} max={g.max_score || 10} color={color} />
              </Panel>
            );
          })}
        </ScrollView>
      )}

      {/* ADD USER SHEET */}
      <Sheet visible={addUserOpen} title="Add New User" onClose={() => setAddUserOpen(false)}>
        <InputField label="Full Name *"  value={newUser.name}     onChangeText={v => setNewUser(p => ({ ...p, name: v }))}     placeholder="e.g. John Smith" />
        <InputField label="Username *"   value={newUser.username} onChangeText={v => setNewUser(p => ({ ...p, username: v }))} placeholder="e.g. john123" autoCapitalize="none" />
        <InputField label="Password *"   value={newUser.password} onChangeText={v => setNewUser(p => ({ ...p, password: v }))} placeholder="Min 6 characters" secureTextEntry />
        <InputField label="Email"        value={newUser.email}    onChangeText={v => setNewUser(p => ({ ...p, email: v }))}    placeholder="e.g. john@school.edu" keyboardType="email-address" autoCapitalize="none" />

        <MonoText style={{ color: C.t2, fontSize: 9, fontWeight: '700', letterSpacing: 1.4, marginBottom: 10, textTransform: 'uppercase' }}>Role *</MonoText>
        <View style={{ flexDirection: 'row', gap: 8, marginBottom: 20 }}>
          {['student', 'teacher', 'admin'].map(r => {
            const rc = ROLE_COLOR[r];
            return (
              <TouchableOpacity key={r}
                style={{ flex: 1, backgroundColor: newUser.role === r ? rc + '18' : C.bg2, borderRadius: 10, paddingVertical: 11, alignItems: 'center', borderWidth: 1, borderColor: newUser.role === r ? rc + '50' : C.border }}
                onPress={() => setNewUser(p => ({ ...p, role: r }))}>
                <MonoText style={{ color: newUser.role === r ? rc : C.t2, fontSize: 12, fontWeight: '700', textTransform: 'capitalize' }}>{r}</MonoText>
              </TouchableOpacity>
            );
          })}
        </View>
        <PrimaryButton label="Create User" onPress={addUser} loading={addUserLoading} icon="+" color={C.cyan} />
      </Sheet>

      {/* ADD SUBJECT SHEET */}
      <Sheet visible={addSubOpen} title="Add New Subject" onClose={() => setAddSubOpen(false)}>
        <InputField label="Subject Name *" value={newSub.name} onChangeText={v => setNewSub(p => ({ ...p, name: v }))} placeholder="e.g. Data Structures" />
        <InputField label="Subject Code *" value={newSub.code} onChangeText={v => setNewSub(p => ({ ...p, code: v.toUpperCase() }))} placeholder="e.g. DS101" autoCapitalize="characters" />
        <PrimaryButton label="Add Subject" onPress={addSubject} loading={addSubLoading} icon="+" color={C.green} />
      </Sheet>

      {/* ASSIGN TEACHER SHEET */}
      <Sheet visible={assignOpen} title={`Assign Teacher — ${assignSubject?.name || ''}`} onClose={() => setAssignOpen(false)}>
        <Text style={{ color: C.t1, fontSize: 13, marginBottom: 16 }}>Select a teacher to assign to this subject:</Text>
        {teachers.map(t => (
          <TouchableOpacity key={t.id}
            style={[SS.panel, { flexDirection: 'row', alignItems: 'center', marginBottom: 8, borderColor: assignTeacherId === String(t.id) ? C.borderB : C.border }]}
            onPress={() => setAssignTeacherId(String(t.id))}>
            <Avatar initials={t.name.split(' ').map(w => w[0]).join('').slice(0, 2).toUpperCase()} color={C.cyan} size={36} />
            <View style={{ flex: 1, marginLeft: 12 }}>
              <Text style={{ color: C.t0, fontSize: 13, fontWeight: '700' }}>{t.name}</Text>
              <MonoText style={{ color: C.t2, fontSize: 10, marginTop: 2 }}>@{t.username}</MonoText>
            </View>
            {assignTeacherId === String(t.id) && (
              <View style={{ width: 22, height: 22, borderRadius: 11, backgroundColor: C.cyan, justifyContent: 'center', alignItems: 'center' }}>
                <Text style={{ color: C.bg0, fontSize: 11, fontWeight: '800' }}>✓</Text>
              </View>
            )}
          </TouchableOpacity>
        ))}
        <View style={{ height: 16 }} />
        <PrimaryButton label="Assign Teacher" onPress={assignTeacher} color={C.cyan} />
      </Sheet>

    </SafeAreaView>
  );
}

// ─────────────────────────────────────────────────────────────────────
// ROOT
// ─────────────────────────────────────────────────────────────────────
export default function App() {
  const [user, setUser] = useState(null);
  if (!user)              return <LoginScreen onLogin={setUser} />;
  if (user.role === 'admin')   return <AdminDashboard   user={user} onLogout={() => setUser(null)} />;
  if (user.role === 'teacher') return <TeacherDashboard user={user} onLogout={() => setUser(null)} />;
  return                               <StudentDashboard user={user} onLogout={() => setUser(null)} />;
}

// ─────────────────────────────────────────────────────────────────────
// STYLESHEET
// ─────────────────────────────────────────────────────────────────────
const SS = StyleSheet.create({
  topNav:       { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: 16, paddingVertical: 14, borderBottomWidth: 1, borderColor: C.border, backgroundColor: C.bg1, position: 'relative' },
  input:        { backgroundColor: C.bg2, borderRadius: 10, height: 46, paddingHorizontal: 14, color: C.t0, fontSize: 14, borderWidth: 1, borderColor: C.border },
  primaryBtn:   { height: 48, borderRadius: 10, justifyContent: 'center', alignItems: 'center', borderWidth: 1, elevation: 0 },
  primaryBtnText: { fontSize: 15, fontWeight: '800', letterSpacing: 0.4 },
  panel:        { backgroundColor: C.bg2, borderRadius: 12, padding: 16, borderWidth: 1, borderColor: C.border, position: 'relative', overflow: 'hidden' },
  panelHeader:  { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: 16, paddingVertical: 12, borderBottomWidth: 1, borderColor: C.border, backgroundColor: C.bg3 },
  statTile:     { backgroundColor: C.bg2, borderRadius: 12, padding: 14, borderWidth: 1, borderColor: C.border, margin: 3, position: 'relative', overflow: 'hidden' },
  searchRow:    { flexDirection: 'row', alignItems: 'center', backgroundColor: C.bg2, borderRadius: 10, paddingHorizontal: 12, height: 40, borderWidth: 1, borderColor: C.border },
  scorePill:    { flexDirection: 'row', alignItems: 'baseline', gap: 1, borderRadius: 8, paddingHorizontal: 10, paddingVertical: 5, borderWidth: 1, minWidth: 50, justifyContent: 'center' },
  tHead:        { flexDirection: 'row', paddingHorizontal: 4, paddingVertical: 8, marginBottom: 4 },
  tHCell:       { color: C.t2, fontSize: 9, fontWeight: '700', letterSpacing: 1 },
  tRow:         { flexDirection: 'row', alignItems: 'center', backgroundColor: C.bg2, borderRadius: 10, padding: 12, marginBottom: 7, borderWidth: 1, borderColor: C.border },
  scanBtn:      { backgroundColor: C.cyanDim, borderRadius: 8, paddingHorizontal: 10, paddingVertical: 6, borderWidth: 1, borderColor: C.borderB },
  addBtn:       { backgroundColor: C.bg2, borderRadius: 8, paddingHorizontal: 12, paddingVertical: 7, borderWidth: 1 },
});
