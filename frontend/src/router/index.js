import { createRouter, createWebHistory } from 'vue-router'

const Home = () => import('../views/Home.vue')
const Me = () => import('../views/Me.vue')
const Users = () => import('../views/Users.vue')
const Sync = () => import('../views/Sync.vue')
const Personal = () => import('../views/Personal.vue')
const Rankings = () => import('../views/Rankings.vue')
const Heroes = () => import('../views/Heroes.vue')
const Party = () => import('../views/Party.vue')
const Battles = () => import('../views/Battles.vue')
const Fun = () => import('../views/Fun.vue')
const Lanes = () => import('../views/Lanes.vue')
const RandomDraft = () => import('../views/RandomDraft.vue')
const Agent = () => import('../views/Agent.vue')
const ShareView = () => import('../views/ShareView.vue')
const ActivityLogs = () => import('../views/ActivityLogs.vue')
const NightReport = () => import('../views/NightReport.vue')

export default createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'home', component: Home },
    { path: '/me', name: 'me', component: Me },
    { path: '/users', name: 'users', component: Users, meta: { allowAnonymous: true } },
    { path: '/sync', name: 'sync', component: Sync },
    { path: '/personal', name: 'personal', component: Personal },
    { path: '/rankings', name: 'rankings', component: Rankings },
    { path: '/heroes', name: 'heroes', component: Heroes },
    { path: '/lanes', name: 'lanes', component: Lanes },
    { path: '/random-draft', name: 'random-draft', component: RandomDraft },
    { path: '/party', name: 'party', component: Party },
    { path: '/battles', name: 'battles', component: Battles },
    { path: '/fun', name: 'fun', component: Fun },
    { path: '/night-report', name: 'night-report', component: NightReport },
    {
      path: '/night-report/share/:token',
      name: 'night-report-share',
      component: NightReport,
      meta: { allowAnonymous: true, minimalLayout: true }
    },
    { path: '/agent', name: 'agent', component: Agent },
    { path: '/logs', name: 'logs', component: ActivityLogs },
    { path: '/share/:token', name: 'share', component: ShareView, meta: { minimalLayout: true } }
  ]
})
