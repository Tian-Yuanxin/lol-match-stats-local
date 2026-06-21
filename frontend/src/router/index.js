import { createRouter, createWebHistory } from 'vue-router'
import Home from '../views/Home.vue'
import Users from '../views/Users.vue'
import Sync from '../views/Sync.vue'
import Personal from '../views/Personal.vue'
import Rankings from '../views/Rankings.vue'
import Heroes from '../views/Heroes.vue'
import Party from '../views/Party.vue'
import Battles from '../views/Battles.vue'
import Fun from '../views/Fun.vue'
import Lanes from '../views/Lanes.vue'
import RandomDraft from '../views/RandomDraft.vue'
import Agent from '../views/Agent.vue'
import ShareView from '../views/ShareView.vue'
import ActivityLogs from '../views/ActivityLogs.vue'
import NightReport from '../views/NightReport.vue'

export default createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'home', component: Home },
    { path: '/users', name: 'users', component: Users },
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
