import Layout from '@/layouts/index.vue'
import DashboardIcon from '@/assets/test-img/icon_menu_zhuye.svg'

export default [
  {
    path: '/dashboard',
    component: Layout,
    redirect: '/dashboard/base',
    name: 'dashboard',
    meta: { title: '工作台', icon: DashboardIcon, single: false },
    children: [
      {
        path: 'base',
        name: 'DashboardBase',
        component: () => import('@/pages/dashboard/base/index.vue'),
        meta: { title: '概览仪表盘' }
      },
      {
        path: 'diagnosis',
        name: 'DiagnosisWorkbench',
        component: () => import('@/pages/diagnosis/index.vue'),
        meta: { title: 'AI 故障诊断' }
      }
    ]
  }
]
